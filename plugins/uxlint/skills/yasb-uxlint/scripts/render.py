"""Renders YASB 3 addons under chosen conditions, and reports what it saw.

    python render.py --yasb <YASB checkout or install folder> --case <case.json> --out <folder> [--full]

--full also clicks the widget with its popup open and removes the widget after the pictures. references/checks.md, in
the skill's folder, lists every check.

A case is a JSON file. Paths in it are relative to the case file. Every key but "name" and "addons" is optional:

    {
      "name": "weather-offline",                       names the pictures and the report
      "situation": "The forecast service is down",     what the case shows, in plain words, for the report
      "addons": {"john.weather": "../my-weather"},     addon id: its folder; a theme or layout by its manifest type
      "widgets": ["john.weather"],                     the widgets on the bar, in order
      "theme": "default",                              "default" for YASB's own, or an installed theme's id
      "scheme": "dark",                                "dark" or "light"; dark when left out
      "accent": "#0078D4",                             Windows' accent color; Windows' default blue when left out
      "edge": "top",                                   "top", "bottom", "left" or "right"
      "scale": 1.0,                                    the display scale, such as 1.5
      "revision": 1,                                   load each file under ?revision=N, as YASB does after a change
      "open": "john.weather",                          the widget whose popup to open
      "settings": {"john.weather": {"apiUrl": "..."}}, set on a widget's settings before Component.onCompleted,
                                                       lists and objects too
      "replace": {"john.weather/location.ps1": "fakes/location.ps1"},  an addon's file swapped for a fake
      "files": {"local/YASB/data/x/y.json": "fixtures/y.json"},   files written under the temporary root
      "env": {"TOKEN": "fake"},                        environment variables, as YASB's .env would set them
      "serve": [{"port": 18085, "status": 200, "delay": 0, "routes": {"/forecast.json": "fixtures/sunny.json",
                 "/slow.json": {"file": "fixtures/a.json", "status": 503, "delay": 3000, "type": "text/plain"}}}],
                                                       a fake server, answering GET and POST by path without its
                                                       query; a route is a file, or one with its own status, delay in
                                                       ms and Content-Type, which is the file's by its extension when
                                                       left out. Each run gets a free port in its place, and
                                                       127.0.0.1:18085 and localhost:18085 change to match, in the
                                                       case's text, in the text files that files and replace copy and
                                                       in the server's own text answers, as does a setting that is the
                                                       number 18085 alone, so cases can run side by side
      "wait": 4000,                                    milliseconds to wait after opening the popup
      "actions": [{"widget": "john.weather", "eval": "showDay(1)", "wait": 0}],  QML run in turn after opening and
                                                       its wait, in the widget's scope, each followed by its own wait in
                                                       ms, then 800 ms before the pictures
      "expect": [{"widget": "john.weather", "eval": "days.count > 0", "equals": true}],  QML that should be true
      "allow": ["can't be read"],                      warnings the case expects, as regular expressions
      "theme-check": false,                            fail on contrast a see-through theme loses over a desktop
      "bars": 1,                                       2 adds a second bar with the same widgets, on the opposite edge
      "screen": {"width": 1366, "height": 768},        a smaller screen: fails a popup bigger than its room, at the
                                                       case's scale, with nothing in it that scrolls
      "fixed-colors": ["#ffcc00"],                     colors that stay the same in every theme by design, such as a
                                                       logo's, left out of the theme-color comparison
      "idle-budget": {"runs": 1, "requests": 1, "timer": 1000, "interval": 30000},  --full: allowed while closed
      "skip": ["idle-cost"],                           kinds of finding to leave out of this case
      "quiet": ["per-bar"]                             kinds of finding to report as notes instead of failures
    }

A uxlint.json beside the cases holds keys every case in that folder shares, "skip" and "quiet" among them:
    {"quiet": ["idle-cost"], "idle-budget": {"requests": 2}, "notes": {"fixed-colors": "why they stay the same"}}
"notes" is for people, and any case can have it too.

Requests to anywhere but this PC (127.0.0.1, localhost) are turned away and fail the case, so an addon can't reach
a real service with a fake token.

It lays out a temporary config folder, %LOCALAPPDATA%, %APPDATA% and home folder, so nothing of the user's is read
or written, by the addon or by a script it runs. It starts Qt as
YASB does, with the FluentWinUI3 style, puts a stand-in bar at the screen edge and opens the popup.

It renders on the screen: the bar and the popup are real windows that show for a moment, at the case's scale whatever
Windows' own display scaling is. --offscreen renders in memory instead, on a screen of Qt's own the size of the main
monitor, so nothing shows, but only light cases: Qt's offscreen platform has no theme, so it can't do dark mode. Its
software renderer also blends see-through colors otherwise than the Direct3D that YASB uses, so there's no see-through
check there. A real BarBase needs YASB's Python side, so each widget's
`required property BarBase bar` becomes an Item with the theme and edge, in a row or column.

The report, <name>.json in the out folder, lists the pictures, the QML warnings that name an addon's file, the popup's
place, and failed checks. The exit code is 1 when a check failed.
"""

import argparse
from collections import Counter
import http.server
import json
import mimetypes
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import weakref
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
parser.add_argument("--yasb", required=True, help="YASB's repository with its packages installed, or its install folder")
parser.add_argument("--case", required=True, help="the case file")
parser.add_argument("--out", required=True, help="the folder for the pictures and the report")
parser.add_argument("--baseline", help="a folder of earlier pictures to compare with, such as a release's")
parser.add_argument("--full", action="store_true",
                    help="after the pictures, also click the widget again and remove it, which takes longer")
parser.add_argument("--offscreen", action="store_true",
                    help="render in memory instead of on the screen: light cases only, as Qt's offscreen platform "
                         "has no dark mode")
args = parser.parse_args()
args.on_screen = not args.offscreen

case_file = Path(args.case).resolve()
case = json.loads(case_file.read_text(encoding="utf-8"))
base = case_file.parent
# uxlint.json beside the cases holds what every case there shares: kinds of finding to skip, kinds to report as
# notes only, defaults for any case key, such as "idle-budget", and "notes", for people, which uxlint leaves alone.
# A case's own keys win
project_file = base / "uxlint.json"
project = json.loads(project_file.read_text(encoding="utf-8")) if project_file.is_file() else {}
skipped_kinds = set(project.get("skip", [])) | set(case.get("skip", []))
quiet_kinds = set(project.get("quiet", [])) | set(case.get("quiet", []))
case = {key: value for key, value in project.items() if key not in ("skip", "quiet", "notes")} | case
out = Path(args.out).resolve()
out.mkdir(parents=True, exist_ok=True)
name = case["name"]


def free_port() -> int:
    import socket  # noqa: PLC0415
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def with_ports(value, ports: dict[int, int]):
    """The case with each fake server's address moved to its run's own port, in every string."""
    if isinstance(value, dict):
        return {key: with_ports(item, ports) for key, item in value.items()}
    if isinstance(value, list):
        return [with_ports(item, ports) for item in value]
    if isinstance(value, str):
        for old, new in ports.items():
            value = re.sub(rf"\b(127\.0\.0\.1|localhost):{old}\b", rf"\g<1>:{new}", value)
    return value


def with_port_numbers(value, ports: dict[int, int]):
    """Settings with a served port given as a number on its own, such as a serverPort beside a serverHost."""
    if isinstance(value, dict):
        return {key: with_port_numbers(item, ports) for key, item in value.items()}
    if isinstance(value, list):
        return [with_port_numbers(item, ports) for item in value]
    if isinstance(value, int) and not isinstance(value, bool):
        return ports.get(value, value)
    return value


def copy_with_ports(source: Path, target: Path) -> None:
    """Copies a fixture, moving fake servers' addresses in a text file as in the case, such as a calendar's link in
    a widget's saved data, or a copy of a file with a service's address in it."""
    try:
        # Bytes, so a file's line endings stay as they are
        text = source.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        shutil.copyfile(source, target)
        return
    target.write_text(with_ports(text, ports), encoding="utf-8", newline="")


# Cases that run side by side would share their fake servers' ports: each run takes free ones
ports = {spec["port"]: free_port() for spec in case.get("serve", [])}
case = with_ports(case, ports)
if "settings" in case:
    case["settings"] = with_port_numbers(case["settings"], ports)
for spec in case.get("serve", []):
    spec["port"] = ports.get(spec["port"], spec["port"])

# Named after the case, so a path the addon shows, such as a file it couldn't read, is the same in every run and a
# baseline's picture still matches; a folder still in use, from a run of the same case at the same time, gets a new one
# Only letters, digits, _ and -, so the name can't climb out of the folder, such as ".."; the folder deleted first is
# always one directly inside it
roots = (Path(tempfile.gettempdir()) / "yasb-uxlint").resolve()
root = roots / (re.sub(r"[^\w-]", "_", str(case["name"])) or "case")
if root.parent != roots:
    sys.exit(f"case name {case['name']!r} doesn't make a folder name")
shutil.rmtree(root, ignore_errors=True)
try:
    root.mkdir(parents=True)
except FileExistsError:
    root = Path(tempfile.mkdtemp(prefix="yasb-uxlint-"))
config = root / "config"
local = root / "local"
config.mkdir()
local.mkdir()
def windows_scale() -> float:
    """Windows' display scaling for the main monitor, such as 1.5 for 150%."""
    import ctypes  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415

    monitor = ctypes.windll.user32.MonitorFromPoint(wintypes.POINT(0, 0), 1)  # MONITOR_DEFAULTTOPRIMARY
    percent = ctypes.c_uint(100)
    ctypes.windll.shcore.GetScaleFactorForMonitor(monitor, ctypes.byref(percent))
    return percent.value / 100 if percent.value else 1.0


def screen_pixels() -> tuple[int, int]:
    """The main monitor's resolution in pixels, which a case at 100% fills on the screen."""
    import ctypes  # noqa: PLC0415

    screen = ctypes.windll.user32.GetDC(0)
    try:
        width, height = ctypes.windll.gdi32.GetDeviceCaps(screen, 118), ctypes.windll.gdi32.GetDeviceCaps(screen, 117)
    finally:
        ctypes.windll.user32.ReleaseDC(0, screen)
    return (width, height) if width > 0 and height > 0 else (1920, 1080)


# Fonts installed for this user only, which the offscreen platform loads by hand
user_fonts = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"
os.environ["YASB_CONFIG_HOME"] = str(config)
# The user's home and roaming folders too, so an addon, or a script it runs, that reads ~ or %APPDATA%, such as
# ~/.config or a program's sign-in, finds an empty folder of the case's own instead of the user's files
home = root / "home"
(home / "AppData" / "Roaming").mkdir(parents=True)
os.environ.update({"USERPROFILE": str(home), "HOME": str(home), "APPDATA": str(home / "AppData" / "Roaming"),
                   "HOMEDRIVE": home.drive, "HOMEPATH": str(home)[len(home.drive):]})
os.environ["LOCALAPPDATA"] = str(local)
if args.on_screen:
    # The case's scale, not the screen's: Qt multiplies Windows' display scaling for the main monitor by its scale
    # factor, so dividing the case's scale by it leaves a case at 100% at 100% on any monitor. Turning Qt's own
    # scaling off instead stops YASB's popups from opening
    os.environ["QT_SCALE_FACTOR"] = str(case.get("scale", 1) / windows_scale())
else:
    # Qt's offscreen platform: windows draw into memory, focus and keys stay inside Qt, and the pointer isn't moved.
    # It reads fonts from a folder, Windows' own, and its screen from a file: the main monitor's size at 100%, as on
    # the screen, so a case lays out the same both ways. Qt splits the platform's options at colons, so the file's
    # path must be relative, which it is when it sits under the current folder's drive
    width, height = screen_pixels()
    screens = root / "screens.json"
    screens.write_text(json.dumps({"screens": [{"name": "Offscreen", "x": 0, "y": 0, "width": width,
                                                "height": height, "logicalDpi": 96, "logicalBaseDpi": 96,
                                                "dpr": 1}]}), encoding="utf-8")
    if Path.cwd().drive.casefold() != root.drive.casefold():
        os.chdir(root)
    os.environ["QT_QPA_PLATFORM"] = "offscreen:configfile=" + os.path.relpath(screens).replace("\\", "/")
    os.environ["QT_QPA_FONTDIR"] = str(Path(os.environ.get("SystemRoot", "C:\\Windows")) / "Fonts")
    os.environ["QT_SCALE_FACTOR"] = str(case.get("scale", 1))
offscreen = not args.on_screen
# Qt's offscreen platform has no theme: Application.styleHints.colorScheme stays Unknown whatever is asked, so YASB's
# themes and the FluentWinUI3 style draw light. A dark case there would pass for one it isn't
if offscreen and case.get("scheme", "dark") == "dark":
    sys.exit(f"{case['name']}: a dark case can't render offscreen, which has no dark mode; render it on the screen")
os.environ.update({key: str(value) for key, value in case.get("env", {}).items()})

yasb = Path(args.yasb).resolve()
sys.path.insert(0, str(yasb / "src" if (yasb / "src").is_dir() else yasb))

from PyQt6.QtCore import (  # noqa: E402
    QEventLoop, QObject, QPointF, QRect, QRectF, Qt, QTimer, QUrl, qInstallMessageHandler,
)
from PyQt6.QtGui import QColor, QCursor, QGuiApplication, QImage, QPainter, QPalette, QPen  # noqa: E402
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkRequest  # noqa: E402
from PyQt6.QtQml import (  # noqa: E402
    QQmlComponent, QQmlEngine, QQmlExpression, QQmlNetworkAccessManagerFactory, QQmlProperty,
)
from PyQt6.QtQuick import QQuickItem, QQuickWindow  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6 import sip  # noqa: E402

from core.qml_types import register_qml_types  # noqa: E402  # type: ignore
from core.services.process import process as process_module  # noqa: E402  # type: ignore
from core.utils import notifier as notifier_module  # noqa: E402  # type: ignore
from settings import QML_IMPORT_PATH  # noqa: E402  # type: ignore

# Every Process the addons make, and every program they run, with when: to see what runs while nobody looks, and
# whether each bar runs its own copy. Process runs each program through _start, on a thread of its own
process_objects: list[weakref.ref] = []
runs: list[tuple[float, str, int]] = []
_process_init = process_module.Process.__init__
_process_start = process_module._start


def tracked_init(self, parent=None) -> None:  # type: ignore[no-untyped-def]
    _process_init(self, parent)
    process_objects.append(weakref.ref(self))


def counted_start(settings, handle, line):  # type: ignore[no-untyped-def]
    runs.append((time.monotonic(), command_text(settings["command"]), id(settings)))
    return _process_start(settings, handle, line)


def command_text(command: object) -> str:
    return command if isinstance(command, str) else " ".join(str(part) for part in command)  # type: ignore[union-attr]


process_module.Process.__init__ = tracked_init
process_module._start = counted_start

KIND_FOLDERS = {"widget": "widgets", "theme": "themes", "layout": "layouts"}
messages: list[str] = []
failures: list[str] = []
notes: list[str] = []
# Every finding as data, for the report: its kind, severity, where it is and what it says
found: list[dict] = []
# Each picture's device pixel ratio, to mark findings on it
picture_ratios: dict[str, float] = {}
# Where a popup's picture shows the popup, in its window: close-ups take its whole width
picture_content: dict[str, QRect] = {}


def finding(kind: str, message: str, severity: str = "failure", picture: str = "", rect: list | None = None,
            **details: object) -> None:
    """Records a finding. severity is "failure", "note", or "change" for a picture that changed from the baseline;
    rect is [x, y, width, height] in the picture's window, in screen units, when the finding has a place."""
    if kind in skipped_kinds:
        return
    if kind in quiet_kinds and severity == "failure":
        severity = "note"
    found.append({"kind": kind, "severity": severity, "message": message, "picture": picture, "rect": rect,
                  **details})
    if severity == "failure":
        failures.append(message)
    elif severity == "note":
        notes.append(message)


def install(addon_id: str, source: Path) -> Path:
    """Copies an addon as yasbc would: without files and folders whose names start with a dot."""
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8-sig"))
    # yasb-addons leaves "type" out of a theme's manifest, as its folder says it: the case's theme is one
    kind = manifest.get("type") or ("theme" if addon_id == case.get("theme") else "widget")
    target = config / KIND_FOLDERS[kind] / addon_id
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(".*"))
    for qml in target.rglob("*.qml"):
        text = qml.read_text(encoding="utf-8")
        loose = re.sub(r"required property BarBase (\w+)", r"required property Item \1", text)
        if loose != text:
            qml.write_text(loose, encoding="utf-8")
    return target


def main_file(folder: Path, addon_id: str) -> Path:
    """The QML file named after the part of the id after the dot, in any case."""
    want = addon_id.split(".", 1)[-1].casefold() + ".qml"
    return next(file for file in folder.iterdir() if file.name.casefold() == want)


folders = {addon_id: install(addon_id, (base / path).resolve()) for addon_id, path in case["addons"].items()}
for target, fake in case.get("replace", {}).items():
    addon_id, _, relative = target.partition("/")
    copy_with_ports(base / fake, folders[addon_id] / relative)
for target, source in case.get("files", {}).items():
    path = root / target
    path.parent.mkdir(parents=True, exist_ok=True)
    copy_with_ports(base / source, path)


def snapshot(folder: Path) -> dict[str, tuple[int, int]]:
    """Each file in an addon's folder, with its size and the time it last changed."""
    return {file.relative_to(folder).as_posix(): (file.stat().st_size, file.stat().st_mtime_ns)
            for file in folder.rglob("*") if file.is_file()}


# The addons' folders as installed, to find files the addons write into them, and %LOCALAPPDATA%\YASB, where an
# addon may write only in its DataFolder, data\<id>
installed = {addon_id: snapshot(folder) for addon_id, folder in folders.items()}
yasb_local = local / "YASB"
yasb_local_before = snapshot(yasb_local) if yasb_local.is_dir() else {}


class Fake(http.server.BaseHTTPRequestHandler):
    """Answers every request on its port with the file for its path, or the server's "default" route. A route is a
    file, or {"file", "status", "delay", "type"} to answer that path otherwise than the server's own status and
    delay. A text answer gets the fake servers' addresses moved to their ports, as the case's files do."""

    server_version = "yasb-uxlint"

    def answer(self) -> None:
        server = self.server
        path = self.path.split("?", 1)[0]
        route = server.routes.get(path, server.routes.get("default"))  # type: ignore[attr-defined]
        route = route if isinstance(route, dict) else {"file": route}
        file = route.get("file")
        body = (base / file).read_bytes() if file else b"{}"
        try:
            body = with_ports(body.decode("utf-8"), ports).encode("utf-8")
        except UnicodeDecodeError:
            pass
        delay = route.get("delay", server.delay)  # type: ignore[attr-defined]
        if delay:
            time.sleep(delay / 1000)
        kind = route.get("type") or (mimetypes.guess_type(str(file))[0] if file else None) or "application/json"
        self.send_response(route.get("status", server.status))  # type: ignore[attr-defined]
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = answer

    def log_message(self, *_: object) -> None:
        pass


for spec in case.get("serve", []):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", spec["port"]), Fake)
    server.routes = spec.get("routes", {})  # type: ignore[attr-defined]
    server.status = spec.get("status", 200)  # type: ignore[attr-defined]
    server.delay = spec.get("delay", 0)  # type: ignore[attr-defined]
    threading.Thread(target=server.serve_forever, daemon=True).start()


def on_message(_mode: object, context: object, message: str) -> None:
    where = getattr(context, "file", None) or ""
    messages.append(f"{where}:{getattr(context, 'line', 0)}: {message}" if where else message)


qInstallMessageHandler(on_message)
app = QGuiApplication(["render", "-style", "FluentWinUI3"])
if offscreen and user_fonts.is_dir():
    from PyQt6.QtGui import QFontDatabase  # noqa: E402
    for font_file in user_fonts.iterdir():
        if font_file.suffix.casefold() in (".ttf", ".otf", ".ttc"):
            QFontDatabase.addApplicationFont(str(font_file))
# On the screen, the real pointer, wherever the user left it, can rest where a popup opens and hover a control, or show
# a tooltip in its pictures: it waits in the corner farthest from the bar, clear of the bar and the popups, and goes
# back at the end. Offscreen there's no pointer to move
pointer_was = QCursor.pos()
if not offscreen:
    corners = app.primaryScreen().geometry()
    QCursor.setPos(corners.right() - 1 if case.get("edge", "top") == "left" else corners.left() + 1,
                   corners.top() + 1 if case.get("edge", "top") == "bottom" else corners.bottom() - 1)
app.styleHints().setColorScheme(Qt.ColorScheme.Dark if case.get("scheme", "dark") == "dark" else Qt.ColorScheme.Light)
# Windows' accent color, which themes read through SystemPalette: the same on every PC, so results repeat
palette = app.palette()
palette.setColor(QPalette.ColorRole.Accent, QColor(case.get("accent", "#0078D4")))
app.setPalette(palette)
# Notifier.toast and Notifier.playSound would show a real Windows toast and play a sound on the user's PC: they're
# kept here instead, with what they'd have shown
notified: list[str] = []


class QuietToasts:
    def show(self, _icon: object, title: str, message: str) -> None:
        notified.append(f"toast: {title}: {message}")


class QuietSound:
    SND_FILENAME = SND_ASYNC = SND_NODEFAULT = 0

    @staticmethod
    def PlaySound(sound: object, _flags: int) -> None:  # noqa: N802
        if sound:
            notified.append(f"sound: {Path(str(sound)).name}")


notifier_module.ToastNotifier = QuietToasts
notifier_module.winsound = QuietSound
register_qml_types()
engine = QQmlEngine()
blocked: list[str] = []
# Every request an addon makes, with when
requests: list[tuple[float, str]] = []
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class LocalOnly(QNetworkAccessManager):
    """Sends a request for anywhere but this PC to a closed local port instead, and notes it."""

    def createRequest(self, operation, request, data=None):  # noqa: N802
        url = request.url()
        if url.scheme() in ("http", "https", "ws", "wss"):
            requests.append((time.monotonic(), url.toString()))
        if url.scheme() in ("http", "https", "ws", "wss") and url.host() not in LOCAL_HOSTS:
            blocked.append(url.toString())
            request = QNetworkRequest(request)
            request.setUrl(QUrl("http://127.0.0.1:9/blocked"))
        return super().createRequest(operation, request, data)


class LocalOnlyFactory(QQmlNetworkAccessManagerFactory):
    def __init__(self) -> None:
        super().__init__()
        self.made: list[QNetworkAccessManager] = []

    def create(self, parent):
        manager = LocalOnly(parent)
        self.made.append(manager)
        return manager


network_factory = LocalOnlyFactory()
engine.setNetworkAccessManagerFactory(network_factory)
engine.addImportPath(QML_IMPORT_PATH)
revision = int(case.get("revision", 1))
case_revision = revision


def wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def url_of(path: Path) -> QUrl:
    url = QUrl.fromLocalFile(str(path))
    if revision:
        url.setQuery(f"revision={revision}")
    return url


def visible_rect(image, ratio: float) -> QRect:
    """The part of a window's picture that isn't fully clear, in screen units."""
    image = image.convertToFormat(image.Format.Format_ARGB32)
    width, height = image.width(), image.height()
    data = image.constBits().asstring(image.sizeInBytes())
    stride = image.bytesPerLine()
    rows = [y for y in range(height) if any(data[y * stride + x * 4 + 3] >= 200 for x in range(0, width, 2))]
    if not rows:
        return QRect()
    top, bottom = rows[0], rows[-1]
    columns = [x for x in range(width) if any(data[y * stride + x * 4 + 3] >= 200 for y in range(top, bottom + 1, 2))]
    left, right = columns[0], columns[-1]
    return QRect(round(left / ratio), round(top / ratio), round((right - left + 1) / ratio),
                 round((bottom - top + 1) / ratio))


TOOLTIP_CLASS = re.compile(r"tool_?tip", re.IGNORECASE)


def attached(item: QObject, expression: str) -> str:
    """An attached property such as ToolTip.text, read in the item's own file, or "" when there's none."""
    context = engine.contextForObject(item)
    if context is None:
        return ""
    evaluated = QQmlExpression(context, item, expression)
    value, _ = evaluated.evaluate()
    return value if isinstance(value, str) and not evaluated.hasError() else ""


def has_tooltip(item: QQuickItem, levels: int = 4) -> bool:
    """Whether the item, or one of its parents up to levels above it, shows a tooltip with text."""
    current: QQuickItem | None = item
    for _ in range(levels + 1):
        if current is None:
            return False
        if attached(current, "ToolTip.text"):
            return True
        for child in current.children():
            if TOOLTIP_CLASS.search(child.metaObject().className()) and child.property("text"):
                return True
        current = current.parentItem()
    return False


def says_something(text: object) -> bool:
    """Whether a button's text has words, not only icon-font glyphs, which sit in Unicode's private use areas."""
    if not isinstance(text, str):
        return False
    return any(not (0xE000 <= ord(char) <= 0xF8FF or ord(char) >= 0xF0000) for char in text if not char.isspace())


def on_screen(item: QQuickItem) -> bool:
    """Visible and not see-through, here and in every parent."""
    current: QQuickItem | None = item
    while current is not None:
        if not current.isVisible() or current.opacity() == 0:
            return False
        current = current.parentItem()
    return True


def descendants(item: QQuickItem):
    for child in item.childItems():
        yield child
        yield from descendants(child)


def type_name(item: QObject) -> str:
    """The item's QML type, such as CheckBox, without Qt's prefixes and suffixes."""
    name = re.sub(r"_QML(TYPE)?_\d+$", "", item.metaObject().className())
    return re.sub(r"^QQuick", "", name)


def shows_words(item: QQuickItem) -> bool:
    """Whether a button or a list's row shows words through what's inside it, such as a contentItem of its own or a
    delegate's labels, even with its own text empty."""
    return any(has_text(inner) and on_screen(inner) and says_something(inner.property("text"))
               for inner in descendants(item))


def design_problems(window: QQuickWindow) -> list[dict]:
    """Text cut off without a tooltip, icon-only buttons without a tooltip, and check boxes or switches without text or
    an accessible name."""
    problems = []
    for item in descendants(window.contentItem()):
        if not on_screen(item):
            continue
        meta = item.metaObject()
        where = item.mapToScene(QPointF(0, 0))
        spot = [round(where.x()), round(where.y())]
        rect = spot + [round(item.width()), round(item.height())]
        if meta.indexOfProperty("truncated") >= 0 and item.property("truncated") and item.property("text"):
            if not has_tooltip(item):
                problems.append({"kind": "cut off", "text": item.property("text"), "at": spot, "rect": rect})
        elif meta.indexOfProperty("checkable") >= 0 and meta.indexOfProperty("pressed") >= 0 \
                and not says_something(item.property("text")) and not shows_words(item):
            # A button with only an icon says what it does on hover; a check box or switch sits by its own label,
            # so a name for screen readers is enough
            if item.property("checkable"):
                if not attached(item, "Accessible.name") and not has_tooltip(item, 1):
                    problems.append({"kind": "unnamed toggle", "text": type_name(item), "at": spot, "rect": rect})
            elif not has_tooltip(item, 1):
                problems.append({"kind": "icon button", "text": attached(item, "Accessible.name") or type_name(item),
                                 "at": spot, "rect": rect})
    return problems


def number_of(item: QObject, name: str) -> int:
    """An enum or flag property as a number. PyQt can't convert some of Qt Quick's enums, so QML reads it."""
    context = engine.contextForObject(item)
    if context is None:
        return 0
    expression = QQmlExpression(context, item, f"Number({name})")
    value, _ = expression.evaluate()
    return 0 if expression.hasError() or value is None else int(value)


def addon_item(item: QObject) -> bool:
    """Whether the item is declared in one of the addons' files, not in the style's or YASB's own."""
    context = engine.contextForObject(item)
    if context is None:
        return False
    url = context.baseUrl().toString()
    return any(url.startswith(QUrl.fromLocalFile(str(folder)).toString()) for folder in folders.values())


def has_text(item: QObject) -> bool:
    return item.metaObject().indexOfProperty("text") >= 0 and isinstance(item.property("text"), str)


def clickable(item: QQuickItem) -> bool:
    """A button, a MouseArea that takes a button, or an item with a TapHandler."""
    if not item.isEnabled():
        return False
    meta = item.metaObject()
    if meta.indexOfProperty("checkable") >= 0 and meta.indexOfProperty("pressed") >= 0:
        return True
    if "QQuickMouseArea" in meta.className():
        # A MouseArea's own enabled, which isEnabled() doesn't see: it's apart from the item's
        return bool(item.property("enabled")) and number_of(item, "acceptedButtons") != 0
    return any("TapHandler" in child.metaObject().className() and child.property("enabled")
               for child in item.children())


def related(first: QQuickItem, second: QQuickItem) -> bool:
    """Whether one item is inside the other."""
    for inner, outer in ((first, second), (second, first)):
        current = inner.parentItem()
        while current is not None:
            if current is outer:
                return True
            current = current.parentItem()
    return False


def pixel_size(font) -> float:
    return font.pixelSize() if font.pixelSize() > 0 else font.pointSizeF() * 96 / 72


def usability_problems(window: QQuickWindow) -> list[dict]:
    """In the addon's own items: click targets under 24 px with others too close (WCAG 2.5.8), text that is neither
    elided nor wrapped running over other text, a control or the window's edge, and text under 11 px."""
    items = [item for item in descendants(window.contentItem()) if on_screen(item) and addon_item(item)]
    targets = [(item, visible_area(item)) for item in items if clickable(item)]
    targets = [(item, area) for item, area in targets if not area.isEmpty()]
    problems = []
    for item, area in targets:
        # A target's own size: a row scrolled half out of a list is as big as it is, only partly in view
        if item.width() >= 24 and item.height() >= 24:
            continue
        centre = area.center()
        for other, other_area in targets:
            if other is item or related(item, other):
                continue
            if other_area.width() >= 24 and other_area.height() >= 24:
                nearest_x = min(max(centre.x(), other_area.left()), other_area.right())
                nearest_y = min(max(centre.y(), other_area.top()), other_area.bottom())
                close = ((centre.x() - nearest_x) ** 2 + (centre.y() - nearest_y) ** 2) ** 0.5 < 12
            else:
                gap = other_area.center() - centre
                close = (gap.x() ** 2 + gap.y() ** 2) ** 0.5 < 24
            if close:
                label = item.property("text") if has_text(item) and says_something(item.property("text")) else ""
                problems.append({"kind": "small-target", "text": label or attached(item, "Accessible.name")
                                 or type_name(item), "size": [round(area.width()), round(area.height())],
                                 "rect": [round(area.left()), round(area.top()), round(area.width()),
                                          round(area.height())]})
                break
    content = window.contentItem().mapRectToScene(QRectF(0, 0, window.contentItem().width(),
                                                          window.contentItem().height()))
    others = [(item, visible_area(item)) for item in items if has_text(item) or clickable(item)]
    for item in items:
        meta = item.metaObject()
        if not all(meta.indexOfProperty(name) >= 0 for name in ("text", "contentWidth", "font")) \
                or not has_text(item) or not says_something(item.property("text")):
            continue
        box = item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))
        if pixel_size(item.property("font")) < 11:
            problems.append({"kind": "small-text", "text": item.property("text"),
                             "size": round(pixel_size(item.property("font")), 1),
                             "rect": [round(box.left()), round(box.top()), round(box.width()), round(box.height())]})
        # Qt numbers Text.ElideNone 3 (ElideLeft is 0); Text.NoWrap is 0
        if meta.indexOfProperty("elide") < 0 or number_of(item, "elide") != 3 or number_of(item, "wrapMode") != 0:
            continue
        overflow = float(item.property("contentWidth")) - item.width()
        if overflow <= 1:
            continue
        align = number_of(item, "horizontalAlignment")
        if align & 0x2:
            strips = [QRectF(box.left() - overflow, box.top(), overflow, box.height())]
        elif align & 0x4:
            strips = [QRectF(box.left() - overflow / 2, box.top(), overflow / 2, box.height()),
                      QRectF(box.right(), box.top(), overflow / 2, box.height())]
        else:
            strips = [QRectF(box.right(), box.top(), overflow, box.height())]
        hits = [other for other, area in others if other is not item and not related(item, other)
                and any(area.intersects(strip) for strip in strips)]
        outside = any(not content.contains(strip) for strip in strips)
        cut = visible_area(item)
        clipped = any(not cut.contains(strip.center()) for strip in strips)
        if hits or outside or clipped:
            over = ("the window's edge" if outside else "its container's edge" if clipped and not hits
                    else f"\u201c{hits[0].property('text')}\u201d" if has_text(hits[0]) and hits[0].property("text")
                    else type_name(hits[0]))
            problems.append({"kind": "spill", "text": item.property("text"), "over": over,
                             "rect": [round(box.left()), round(box.top()), round(box.width() + overflow),
                                      round(box.height())]})
    return problems


def layout_of(window: QQuickWindow) -> tuple[tuple[int, int], dict]:
    """The size of what the addon shows in a window, and where each text and control is, from its top left."""
    items = [item for item in descendants(window.contentItem())
             if on_screen(item) and item.width() > 0 and item.height() > 0 and addon_item(item)
             and (has_text(item) or clickable(item))]
    rects: dict[tuple, QRectF] = {}
    seen: Counter = Counter()
    for item in items:
        key = (type_name(item), item.property("text") if has_text(item) else "")
        seen[key] += 1
        rects[key + (seen[key],)] = item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))
    if not rects:
        return (0, 0), {}
    bounds = QRectF(next(iter(rects.values())))
    for rect in rects.values():
        bounds = bounds.united(rect)
    return ((round(bounds.width()), round(bounds.height())),
            {key: (round(rect.x() - bounds.x()), round(rect.y() - bounds.y()), round(rect.width()),
                   round(rect.height())) for key, rect in rects.items()})


def jump_between(first: tuple, last: tuple) -> str:
    """What moved between two layouts by more than 4 px, in words, or ""."""
    (first_size, first_items), (last_size, last_items) = first, last
    if abs(first_size[0] - last_size[0]) > 4 or abs(first_size[1] - last_size[1]) > 4:
        return f"changed size from {first_size[0]}x{first_size[1]} to {last_size[0]}x{last_size[1]} after it opened"
    moved = [key for key in first_items.keys() & last_items.keys()
             if any(abs(a - b) > 4 for a, b in zip(first_items[key], last_items[key]))]
    if moved:
        example = next((key[1] for key in moved if key[1]), moved[0][0])
        return f"moved {len(moved)} item{'s' if len(moved) != 1 else ''} after it opened, such as \u201c{example}\u201d"
    return ""


def scrolls(window: QQuickWindow) -> bool:
    """Whether anything in the window can scroll, so a popup capped to a small screen still shows everything."""
    return any(item.metaObject().indexOfProperty("flicking") >= 0 for item in descendants(window.contentItem()))


def colors_of(window: QQuickWindow, where: str) -> dict[str, str]:
    """Every color the addon's own items show: text, fills and borders, keyed so the same item in another case of
    another theme has the same key."""
    colors: dict[str, str] = {}
    seen: Counter = Counter()
    for item in descendants(window.contentItem()):
        if not on_screen(item) or not addon_item(item):
            continue
        file = engine.contextForObject(item).baseUrl().fileName()
        text = item.property("text")[:40] if has_text(item) else ""
        key = (where, file, type_name(item), text)
        seen[key] += 1
        label = f"{where}|{file}|{type_name(item)}|{text}|{seen[key]}"
        meta = item.metaObject()
        if meta.indexOfProperty("color") >= 0 and isinstance(item.property("color"), QColor):
            color = item.property("color")
            if color.alpha() > 0 and (has_text(item) or "Rectangle" in meta.className()):
                colors[label + "|color"] = color.name(QColor.NameFormat.HexArgb)
        if "Rectangle" in meta.className():
            # border is a grouped property PyQt can't read, so QML gives its color. A Rectangle reports a 1 px black
            # border it doesn't draw unless one is set, and QML can't tell which, so that one is left out
            expression = QQmlExpression(engine.contextForObject(item), item,
                                        "border.width > 0 && border.color.a > 0 && !(border.width === 1 && "
                                        "Qt.colorEqual(border.color, 'black')) ? String(Qt.rgba(border.color.r, "
                                        "border.color.g, border.color.b, border.color.a)) : ''")
            value, _ = expression.evaluate()
            if isinstance(value, str) and value and not expression.hasError():
                colors[label + "|border"] = QColor(value).name(QColor.NameFormat.HexArgb)
    return colors


BACKDROPS = {"black": (0, 0, 0), "grey": (128, 128, 128), "white": (255, 255, 255)}


def luminance(rgb: tuple[float, float, float]) -> float:
    """WCAG relative luminance of an sRGB color, 0 to 255 a channel."""
    def channel(value: float) -> float:
        value /= 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
    red, green, blue = rgb
    return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)


def contrast_ratio(first: tuple, second: tuple) -> float:
    light, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def blend(top: tuple, alpha: float, under: tuple) -> tuple:
    return tuple(t * alpha + u * (1 - alpha) for t, u in zip(top, under))


def visible_area(item: QQuickItem) -> QRectF:
    """The item's rectangle in the window, cut to every parent that clips, such as a list's viewport."""
    area = item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))
    parent = item.parentItem()
    while parent is not None:
        if parent.clip():
            area = area.intersected(parent.mapRectToScene(QRectF(0, 0, parent.width(), parent.height())))
        parent = parent.parentItem()
    return area


def clip_area(item: QQuickItem, window: QQuickWindow) -> QRectF:
    """What of the window the item can show in: the window, cut to every parent of it that clips."""
    area = QRectF(0, 0, window.width(), window.height())
    parent = item.parentItem()
    while parent is not None:
        if parent.clip():
            area = area.intersected(parent.mapRectToScene(QRectF(0, 0, parent.width(), parent.height())))
        parent = parent.parentItem()
    return area


# How far Qt Quick's controls draw their focus ring outside their edges
FOCUS_RING = 2


def effective_opacity(item: QQuickItem) -> float:
    opacity = 1.0
    current: QQuickItem | None = item
    while current is not None:
        opacity *= current.opacity()
        current = current.parentItem()
    return opacity


def is_large(font) -> bool:
    """WCAG's large text: 24 px, or 18.66 px and bold."""
    pixels = font.pixelSize() if font.pixelSize() > 0 else font.pointSizeF() * 96 / 72
    return pixels >= 24 or (pixels >= 18.66 and font.weight() >= 700)


def contrast_findings(window: QQuickWindow, image) -> list[dict]:
    """Each visible text's contrast against the most common color behind it.

    "ratio" treats that color as opaque: what the addon chose, whatever the theme lets through from the desktop.
    "over" puts it over a black, grey and white desktop, which differs only where the theme is see-through."""
    image = image.convertToFormat(image.Format.Format_ARGB32)
    width, height, stride = image.width(), image.height(), image.bytesPerLine()
    # One 32-bit value a pixel, 0xAARRGGBB, so Counter counts them in C
    pixels = memoryview(image.constBits().asstring(image.sizeInBytes())).cast("I")
    row_length = stride // 4
    ratio = window.devicePixelRatio()
    findings = []
    for item in descendants(window.contentItem()):
        meta = item.metaObject()
        if not all(meta.indexOfProperty(name) >= 0 for name in ("text", "color", "font", "contentWidth")):
            continue
        text = item.property("text")
        if not isinstance(text, str) or not text.strip() or not on_screen(item):
            continue
        area = visible_area(item)
        left, top = max(0, int(area.left() * ratio)), max(0, int(area.top() * ratio))
        right, bottom = min(width, int(area.right() * ratio)), min(height, int(area.bottom() * ratio))
        if right - left < 2 or bottom - top < 2:
            continue
        color = item.property("color")
        alpha = color.alphaF() * effective_opacity(item)
        text_rgb = (color.red(), color.green(), color.blue())
        counts: Counter = Counter()
        for y in range(top, bottom):
            start = y * row_length
            counts.update(pixels[start + left:start + right])
        value = counts.most_common(1)[0][0]
        behind = ((value >> 16) & 255, (value >> 8) & 255, value & 255, value >> 24)
        opaque = behind[:3]
        addon_ratio = round(contrast_ratio(blend(text_rgb, alpha, opaque), opaque), 2)
        ratios = {}
        for backdrop, rgb in BACKDROPS.items():
            background = blend(opaque, behind[3] / 255, rgb)
            ratios[backdrop] = round(contrast_ratio(blend(text_rgb, alpha, background), background), 2)
        place = item.mapToScene(QPointF(0, 0))
        exempt = ("disabled" if not item.isEnabled()
                  else "placeholder" if "Placeholder" in meta.className() else "")
        icon = not says_something(text)
        findings.append({"text": "(icon)" if icon else text, "icon": icon, "ratio": addon_ratio, "over": ratios,
                         "see_through": behind[3] < 255,
                         "color": color.name() + ("" if alpha > 0.995 else f" at {round(alpha * 100)}%"),
                         "behind": "#%02x%02x%02x" % behind[:3],
                         "large": is_large(item.property("font")), "exempt": exempt,
                         "at": [round(place.x()), round(place.y())],
                         "rect": [round(area.left()), round(area.top()), round(area.width()), round(area.height())]})
    return findings


def contrast_report(where: str, picture: str, contrast: list[dict], theme_check: bool) -> None:
    """Findings for text and icons below WCAG's ratio, and notes on what a see-through theme does to them. With
    theme_check, those notes are failures."""
    for item in contrast:
        # WCAG asks 4.5:1 of text, 3:1 of large text, and 3:1 of icons, which it counts as graphics (1.4.11)
        needed = 3.0 if item["large"] or item.get("icon") else 4.5
        if item["exempt"]:
            continue
        label = f"{where}: \"{item['text'][:40]}\" at {item['at']}"
        details = {"text": item["text"], "icon": item.get("icon", False), "ratio": item["ratio"], "needed": needed,
                   "color": item["color"], "behind": item["behind"], "window": where}
        if item["ratio"] < needed:
            finding("contrast", f"{label} has contrast {item['ratio']}:1, needs {needed}:1 ({item['color']} on "
                    f"{item['behind']})", picture=picture, rect=item["rect"], **details)
            continue
        worst = min(item["over"], key=item["over"].get)
        # Offscreen, Qt's software renderer blends see-through layers otherwise than Direct3D, so this is checked on
        # the screen only
        if item["see_through"] and item["over"][worst] < needed and not offscreen:
            finding("see-through", f"{label} drops to {item['over'][worst]}:1 over a {worst} desktop, needs "
                    f"{needed}:1: the theme's background is see-through",
                    severity="failure" if theme_check else "note", picture=picture, rect=item["rect"],
                    **dict(details, ratio=item["over"][worst], desktop=worst))


def mark_pictures() -> None:
    """For each picture with findings that have a place, a copy with a numbered box round each: <picture>-marked.png,
    and a close-up of each box with what's round it: <picture>-mark<N>.png. Each finding gets its number as "mark",
    the copy's name as "marked" and its close-up's as "closeup"."""
    for picture in sorted({entry["picture"] for entry in found if entry["picture"] and entry["rect"]}):
        image = QImage(str(out / picture))
        if image.isNull():
            continue
        ratio = picture_ratios.get(picture, 1.0)
        marked = picture.replace(".png", "-marked.png")
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = painter.font()
        font.setPixelSize(round(11 * ratio))
        font.setBold(True)
        painter.setFont(font)
        seen: dict[tuple, int] = {}
        boxes: dict[int, QRectF] = {}
        for entry in found:
            if entry["picture"] != picture or not entry["rect"]:
                continue
            x, y, width, height = entry["rect"]
            key = (x, y, width, height)
            if key not in seen:
                seen[key] = len(seen) + 1
                box = QRectF((x - 2) * ratio, (y - 2) * ratio, (width + 4) * ratio, (height + 4) * ratio)
                painter.setPen(QPen(QColor("#e8114d"), 2 * ratio))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(box)
                # The number to the left of the box, where it can't cover the box above or below; to the right, or
                # inside, at the picture's edges
                tag = QRectF(box.left() - 17 * ratio, box.top(), 16 * ratio, 15 * ratio)
                if tag.left() < 0:
                    tag.moveLeft(box.right() + ratio)
                if tag.right() > image.width():
                    tag.moveLeft(box.left())
                painter.fillRect(tag, QColor("#e8114d"))
                painter.setPen(QColor("#ffffff"))
                painter.drawText(tag, Qt.AlignmentFlag.AlignCenter, str(seen[key]))
                boxes[seen[key]] = box.united(tag)
            entry["mark"] = seen[key]
            entry["marked"] = marked
            entry["closeup"] = picture.replace(".png", f"-mark{seen[key]}.png")
        painter.end()
        image.save(str(out / marked))
        # Enough round each box to see where it is: in a popup, its whole width and a little above and below; on a
        # bar, 140 px either side and 50 above and below
        content = picture_content.get(picture)
        for number, box in boxes.items():
            around = box.adjusted(-140 * ratio, -50 * ratio, 140 * ratio, 50 * ratio)
            if content is not None and not content.isEmpty():
                around = QRectF(content.left() * ratio, box.top() - 50 * ratio, content.width() * ratio,
                                box.height() + 100 * ratio)
            around = around.toAlignedRect().intersected(image.rect())
            image.copy(around).save(str(out / picture.replace(".png", f"-mark{number}.png")))


def compare(picture: str) -> dict | None:
    """How a picture differs from the baseline's picture of the same name: None when it doesn't, or there's none.

    A pixel counts as changed when a channel moved by more than 16 of 255, so antialiasing noise doesn't; a picture
    counts as changed when more than 0.05% of its pixels did, or its size did. The changed pixels are drawn in
    magenta over a faded copy, as <picture>-diff.png."""
    before_file = Path(args.baseline) / picture
    if not before_file.is_file():
        return {"picture": picture, "change": "new"}
    before = QImage(str(before_file)).convertToFormat(QImage.Format.Format_ARGB32)
    after = QImage(str(out / picture)).convertToFormat(QImage.Format.Format_ARGB32)
    if before.size() != after.size():
        return {"picture": picture, "change": f"size {before.width()}x{before.height()} to "
                                              f"{after.width()}x{after.height()}"}
    old = memoryview(before.constBits().asstring(before.sizeInBytes())).cast("I")
    new = memoryview(after.constBits().asstring(after.sizeInBytes())).cast("I")
    if old == new:
        return None
    row_length = after.bytesPerLine() // 4
    changed = []
    for index, (a, b) in enumerate(zip(old, new)):
        if a != b and any(abs(((a >> shift) & 255) - ((b >> shift) & 255)) > 16 for shift in (0, 8, 16, 24)):
            changed.append(index)
    share = len(changed) / (after.width() * after.height())
    if share <= 0.0005:
        return None
    diff = after.copy()
    painter = QPainter(diff)
    painter.fillRect(diff.rect(), QColor(255, 255, 255, 170))
    painter.end()
    for index in changed:
        diff.setPixelColor(index % row_length, index // row_length, QColor(255, 0, 255))
    diff_name = picture.replace(".png", "-diff.png")
    diff.save(str(out / diff_name))
    return {"picture": picture, "change": f"{share:.2%} of pixels", "diff": diff_name}


def create(path: Path, properties: dict, settings: dict | None = None) -> QObject:
    """Creates a file's root object, with its settings set before Component.onCompleted runs."""
    component = QQmlComponent(engine, url_of(path))
    made = component.beginCreate(engine.rootContext())
    if made is None:
        sys.exit("\n".join(error.toString() for error in component.errors()))
    component.setInitialProperties(made, properties)
    if settings:
        target = made.property("settings")
        for key, value in settings.items():
            # Written as QML would assign it, which also drops a default that is an expression, such as [] or ({}):
            # set plainly, such a default would replace the value as the object completes, after Component.onCompleted
            # had already read the default
            setting = QQmlProperty(target, key)
            if not setting.isValid() or not setting.write(value):
                finding("case", f"{path.name} has no setting {key}")
    component.completeCreate()
    if component.isError():
        sys.exit("\n".join(error.toString() for error in component.errors()))
    return made


# Qt caches a folder's files when it first loads one, so every helper file is written before anything loads
(config / "DefaultTheme.qml").write_text("import Yasb.Themes\n\nTheme {}\n", encoding="utf-8")
edge = case.get("edge", "top")
vertical = edge in ("left", "right")
(config / "StandInBar.qml").write_text("""import QtQuick
import Yasb.Themes

// A stand-in for YASB's bar: a window at the screen's edge, with the theme and edge the widgets read
Window {
    id: window

    required property Theme theme
    required property string edge
    readonly property bool vertical: edge === "left" || edge === "right"
    readonly property int thickness: 40

    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
    color: theme.bar.background
    x: edge === "right" ? Screen.virtualX + Screen.width - thickness : Screen.virtualX
    y: edge === "bottom" ? Screen.virtualY + Screen.height - thickness : Screen.virtualY
    width: vertical ? thickness : Screen.width
    height: vertical ? Screen.height : thickness
    visible: true

    Item {
        objectName: "bar"
        property Theme theme: window.theme
        property string edge: window.edge
        anchors.fill: parent

        Row {
            objectName: "row"
            visible: !window.vertical
            anchors.right: parent.right
            anchors.rightMargin: 8
            anchors.verticalCenter: parent.verticalCenter
            spacing: 12
        }

        Column {
            objectName: "column"
            visible: window.vertical
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 8
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 12
        }
    }
}
""", encoding="utf-8")
theme_id = case.get("theme", "default")
theme_check = bool(case.get("theme-check", False))
theme = create(config / "DefaultTheme.qml" if theme_id == "default" else main_file(folders[theme_id], theme_id), {})
def make_bar(bar_edge: str) -> tuple[QQuickWindow, dict[str, QObject]]:
    """A stand-in bar at an edge, with the case's widgets on it."""
    window = create(config / "StandInBar.qml", {"theme": theme, "edge": bar_edge})
    return window, add_widgets(window, bar_edge)


def add_widgets(window: QQuickWindow, bar_edge: str) -> dict[str, QObject]:
    """The case's widgets, made and put on a bar."""
    upright = bar_edge in ("left", "right")
    holder = window.findChild(QQuickItem, "column" if upright else "row")
    made: dict[str, QObject] = {}
    for addon_id in case.get("widgets", []):
        widget = create(main_file(folders[addon_id], addon_id), {"bar": window.findChild(QQuickItem, "bar")},
                        case.get("settings", {}).get(addon_id))
        widget.setParentItem(holder)
        # A real bar gives each widget its full thickness, which is where a widget places its popup from
        if upright:
            widget.setWidth(window.property("thickness"))
        else:
            widget.setHeight(window.property("thickness"))
        made[addon_id] = widget
    return made


bar_window, widgets = make_bar(edge)
# Which Process objects each bar's widgets made: QML gives them no parent or context to follow, but each bar's
# widgets are made in turn, and a singleton's Process only once, with the first
first_bar_processes = len(process_objects)
second_bar_processes = first_bar_processes
holder = bar_window.findChild(QQuickItem, "column" if vertical else "row")
bar_windows = [bar_window]
# "bars": 2 puts a second bar, with the same widgets, on the opposite edge; only the first is pictured
other_widgets: dict[str, QObject] = {}
if int(case.get("bars", 1)) > 1:
    opposite = {"top": "bottom", "bottom": "top", "left": "right", "right": "left"}[edge]
    second_window, other_widgets = make_bar(opposite)
    second_bar_processes = len(process_objects)
    bar_windows.append(second_window)
wait(1500)
bar_image = bar_window.grabWindow()
bar_image.save(str(out / f"{name}-bar.png"))
picture_ratios[f"{name}-bar.png"] = bar_window.devicePixelRatio()
# A bar is mostly empty: for looking at, the part with the widgets and a little either side
widgets_area = holder.mapRectToScene(QRectF(0, 0, holder.width(), holder.height()))
bar_ratio = bar_window.devicePixelRatio()
if vertical:
    crop = QRectF(0, widgets_area.top() - 40, bar_window.width(), widgets_area.height() + 80)
else:
    crop = QRectF(widgets_area.left() - 240, 0, widgets_area.width() + 480, bar_window.height())
crop = QRectF(crop.left() * bar_ratio, crop.top() * bar_ratio, crop.width() * bar_ratio,
              crop.height() * bar_ratio).toAlignedRect().intersected(bar_image.rect())
bar_crop = bar_image.copy(crop)
# A side bar is a narrow column: twice its size, so it can be read in the report
if vertical:
    bar_crop = bar_crop.scaled(bar_crop.width() * 2, bar_crop.height() * 2, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
bar_crop.save(str(out / f"{name}-bar-crop.png"))
bar_contrast = contrast_findings(bar_window, bar_image)

def popup_windows() -> list[QQuickWindow]:
    """The visible windows but the bar: the popups, and anything else the addons show."""
    return [window for window in app.topLevelWindows()
            if window.isVisible() and isinstance(window, QQuickWindow) and window not in bar_windows]


def click_widget(widget: QQuickItem) -> None:
    """A click on the widget as a user makes one: the bar's window becomes active first, as Windows makes it on a
    press, which is what closes a popup that isn't anchored to the widget."""
    bar_window.requestActivate()
    wait(300)
    centre = widget.mapToScene(QPointF(widget.width() / 2, widget.height() / 2)).toPoint()
    QTest.mouseClick(bar_window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, centre)
    # Off the widget again, or its hover tooltip shows and counts as one more window
    QTest.mouseMove(bar_window, QPointF(4, 4).toPoint())


def window_names(windows: list[QQuickWindow]) -> str:
    """What each window shows, by the type of its first item, such as "BackdropPopup, ToolTip"."""
    names = []
    for window in windows:
        children = window.contentItem().childItems()
        names.append(type_name(children[0]) if children else type_name(window))
    return ", ".join(names)


report: dict = {"name": name, "pictures": [f"{name}-bar.png"], "crops": {f"{name}-bar.png": f"{name}-bar-crop.png"}}
opened = case.get("open")
if opened:
    widget = widgets[opened]
    already = [window for window in app.topLevelWindows()
               if window.isVisible() and isinstance(window, QQuickWindow) and window not in bar_windows]
    if already:
        report["opened_itself"] = True
    elif widget.metaObject().indexOfMethod("togglePopup()") >= 0:
        widget.metaObject().invokeMethod(widget, "togglePopup")
    else:
        popup = next((child for child in widget.findChildren(QObject)
                      if "BackdropPopup" in child.metaObject().className()), None)
        if popup is None:
            finding("popup", f"{opened} has no togglePopup() and no BackdropPopup")
        else:
            popup.metaObject().invokeMethod(popup, "open")
    # Each popup's layout once it first holds still, so an opening animation is over, and again when the wait ends:
    # what moved in between jumped in front of the user
    first_layouts: dict = {}
    previous: dict = {}
    waited, total = 0, int(case.get("wait", 4000))
    while waited < total:
        wait(100)
        waited += 100
        if already:
            continue
        sample = {sip.unwrapinstance(window): layout_of(window) for window in popup_windows()}
        for window, layout in sample.items():
            if window not in first_layouts and previous.get(window) == layout and layout[1]:
                first_layouts[window] = layout
        previous = sample
    settled_layouts = {sip.unwrapinstance(window): layout_of(window) for window in popup_windows()
                       if sip.unwrapinstance(window) in first_layouts}
    for action in case.get("actions", []):
        target = widgets[action["widget"]]
        expression = QQmlExpression(engine.contextForObject(target), target, action["eval"])
        expression.evaluate()
        if expression.hasError():
            finding("case", f"action {action['eval']}: {expression.error().toString()}")
        # An action's own wait, such as for a search that runs after a pause, before the next action
        wait(int(action.get("wait", 0)))
    if case.get("actions"):
        wait(800)
    shown = [window for window in app.topLevelWindows()
             if window.isVisible() and isinstance(window, QQuickWindow) and window not in bar_windows]
    # A slow PC can take longer than the wait to open it: look again for up to 10 seconds before failing
    for _ in range(40):
        if shown:
            break
        wait(250)
        shown = [window for window in app.topLevelWindows()
                 if window.isVisible() and isinstance(window, QQuickWindow) and window not in bar_windows]
    if shown and not already:
        wait(500)
    if not shown:
        finding("popup", f"{opened}'s popup didn't open")
    for number, window in enumerate(shown, 1):
        picture = f"{name}-popup{'' if len(shown) == 1 else number}.png"
        where = f"popup {number}"
        for problem in design_problems(window):
            details = {"text": problem["text"], "window": where}
            if problem["kind"] == "cut off":
                finding("cut-off", f"{where} cuts off \"{problem['text']}\" at {problem['at']} with no tooltip",
                        picture=picture, rect=problem["rect"], **details)
            elif problem["kind"] == "icon button":
                finding("icon-button", f"{where} has an icon-only button \"{problem['text']}\" at {problem['at']} "
                        "with no tooltip", picture=picture, rect=problem["rect"], **details)
            else:
                finding("unnamed-control", f"{where} has a {problem['text']} at {problem['at']} with no text, "
                        "tooltip or Accessible.name", picture=picture, rect=problem["rect"], **details)
        for problem in usability_problems(window):
            details = {"text": problem["text"], "window": where}
            if problem["kind"] == "small-target":
                finding("small-target", f"{where} has a click target \"{problem['text']}\" of "
                        f"{problem['size'][0]}x{problem['size'][1]} px, too close to another",
                        picture=picture, rect=problem["rect"], **details)
            elif problem["kind"] == "small-text":
                finding("small-text", f"{where} shows \"{problem['text'][:60]}\" at {problem['size']} px",
                        severity="note", picture=picture, rect=problem["rect"], **details)
            else:
                finding("spill", f"{where}: \"{problem['text'][:60]}\" runs over {problem['over']}",
                        picture=picture, rect=problem["rect"], **details)
        pointer = sip.unwrapinstance(window)
        if pointer in first_layouts and pointer in settled_layouts:
            moved = jump_between(first_layouts[pointer], settled_layouts[pointer])
            if moved:
                finding("jump", f"{where} {moved}", severity="note", picture=picture, window=where)
        report.setdefault("colors", {}).update(colors_of(window, where))
        image = window.grabWindow()
        image.save(str(out / picture))
        picture_ratios[picture] = window.devicePixelRatio()
        report["pictures"].append(picture)
        measured = contrast_findings(window, image)
        report.setdefault("contrast", []).extend(dict(item, window=where) for item in measured)
        contrast_report(where, picture, measured, theme_check)
        # The window is larger than the popup, with a clear margin, so the popup is where the pixels are
        inside = visible_rect(image, window.devicePixelRatio())
        picture_content[picture] = inside
        visible = inside.translated(window.geometry().topLeft())
        report.setdefault("popups", []).append({"x": visible.x(), "y": visible.y(), "width": visible.width(),
                                                "height": visible.height()})
        spot = widgets[opened].mapToGlobal(QPointF(0, 0))
        report["bar"] = {"window": [bar_window.x(), bar_window.y(), bar_window.width(), bar_window.height()],
                         "widget": [round(spot.x()), round(spot.y()), widgets[opened].width(),
                                    widgets[opened].height()]}
        small_screen = case.get("screen")
        if small_screen and not visible.isEmpty():
            scale = float(case.get("scale", 1))
            room_width = small_screen["width"] / scale - (48 if vertical else 0)
            room_height = small_screen["height"] / scale - (0 if vertical else 48)
            if (visible.width() > room_width or visible.height() > room_height) and not scrolls(window):
                finding("too-tall", f"{where} is {visible.width()}x{visible.height()}, more than the "
                        f"{round(room_width)}x{round(room_height)} left beside the bar on a {small_screen['width']}x"
                        f"{small_screen['height']} screen at {round(scale * 100)}%, and nothing in it scrolls",
                        picture=picture, window=where)
        if visible.isEmpty():
            finding("popup", f"{where} shows nothing", picture=picture)
        elif not window.screen().geometry().contains(visible):
            finding("placement", f"{where} at {visible.x()},{visible.y()} {visible.width()}x{visible.height()} "
                    "leaves the screen", picture=picture, edge=edge)
        elif visible.intersects(bar_window.geometry()):
            finding("placement", f"{where} covers the bar", picture=picture, edge=edge)

# On the bar: a widget wider than a left or right bar, or taller than a top or bottom one, has text the bar's window
# cuts off at its edge, which no text box overflows to show
bar_room = bar_window.contentItem().mapRectToScene(QRectF(0, 0, bar_window.contentItem().width(),
                                                          bar_window.contentItem().height()))
for addon_id, widget in widgets.items():
    for item in [widget, *descendants(widget)]:
        if not has_text(item) or not item.isVisible() or not says_something(item.property("text")) \
                or item.opacity() == 0 or item.width() <= 0:
            continue
        box = item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))
        if not bar_room.adjusted(-1, -1, 1, 1).contains(box):
            past = max(bar_room.left() - box.left(), box.right() - bar_room.right(), bar_room.top() - box.top(),
                       box.bottom() - bar_room.bottom())
            finding("spill", f"bar: \"{str(item.property('text'))[:60]}\" runs {round(past)} px past the bar's "
                    f"edge, which cuts it off", picture=f"{name}-bar.png",
                    rect=[round(box.left()), round(box.top()), round(box.width()), round(box.height())],
                    text=item.property("text"), window="bar")
            break
report.setdefault("contrast", []).extend(dict(item, window="bar") for item in bar_contrast)
report.setdefault("colors", {}).update(colors_of(bar_window, "bar"))
contrast_report("bar", f"{name}-bar.png", bar_contrast, theme_check)

for check in case.get("expect", []):
    widget = widgets[check["widget"]]
    expression = QQmlExpression(engine.contextForObject(widget), widget, check["eval"])
    value, undefined = expression.evaluate()
    if expression.hasError():
        finding("expectation", f"{check['eval']}: {expression.error().toString()}", check=check["eval"])
    elif value != check["equals"]:
        finding("expectation", f"{check['eval']} is {value!r}, not {check['equals']!r}", check=check["eval"])

addon_paths = [str(folder) for folder in folders.values()] + [QUrl.fromLocalFile(str(f)).toString()
                                                              for f in folders.values()]


def names_addon(message: str) -> bool:
    return any(path in message for path in addon_paths)


def unexpected(message: str) -> bool:
    """A warning that names an addon's file and that the case doesn't list in allow."""
    return names_addon(message) and not any(re.search(pattern, message) for pattern in case.get("allow", []))


def run_actions() -> None:
    for action in case.get("actions", []):
        target = widgets[action["widget"]]
        expression = QQmlExpression(engine.contextForObject(target), target, action["eval"])
        expression.evaluate()
        if expression.hasError():
            finding("case", f"action {action['eval']}: {expression.error().toString()}")
        # An action's own wait, such as for a search that runs after a pause, before the next action
        wait(int(action.get("wait", 0)))
    if case.get("actions"):
        wait(800)


def pinned(widget: QObject) -> bool:
    """Whether the widget's popup is pinned open, such as while changes wait to be saved: a click doesn't close it."""
    return any("BackdropPopup" in child.metaObject().className() and child.property("pinned")
               for child in widget.findChildren(QObject))


def live_processes() -> list:
    return [process for process in (ref() for ref in process_objects)
            if process is not None and not sip.isdeleted(process)]


def measure_idle() -> None:
    """With the popup closed, what the addons do in 10 seconds, against the case's budget."""
    budget = {"runs": 1, "requests": 1, "timer": 1000, "interval": 30000} | case.get("idle-budget", {})
    start = time.monotonic()
    wait(10000)
    end = time.monotonic()
    idle_runs = [command for moment, command, _ in runs if start <= moment <= end]
    idle_requests = [url for moment, url in requests if start <= moment <= end]
    timers = []
    for widget in list(widgets.values()):
        for child in widget.findChildren(QObject):
            if (child.metaObject().className() == "QQmlTimer" and child.property("running")
                    and child.property("repeat") and 0 < child.property("interval") < budget["timer"]):
                timers.append(child.property("interval"))
    polling = [process for process in live_processes()
               if process.settings["active"] and 0 < process.settings["interval"] < budget["interval"]]
    report["idle"] = {"runs": len(idle_runs), "requests": len(idle_requests), "timers": timers,
                      "polling": [command_text(process.settings["command"]) for process in polling]}
    if len(idle_runs) > budget["runs"]:
        finding("idle-cost", f"while the popup was closed, helpers ran {len(idle_runs)} times in 10 seconds: "
                + ", ".join(sorted(set(idle_runs)))[:300], severity="failure")
    if len(idle_requests) > budget["requests"]:
        finding("idle-cost", f"while the popup was closed, {len(idle_requests)} requests went out in 10 seconds")
    for interval in timers:
        finding("idle-cost", f"a timer repeats every {interval} ms while the popup is closed")
    for process in polling:
        finding("idle-cost", f"a helper runs every {process.settings['interval']} ms while the popup is closed: "
                f"{command_text(process.settings['command'])[:200]}")


def control_label(item: QQuickItem) -> str:
    """A control's name for a finding: its text, its accessible name, or its type with the text it sits on or in, or
    else with where it is, so two of the same type, such as two MouseAreas, read as two problems."""
    text = item.property("text") if has_text(item) else ""
    own = (text if says_something(text) else "") or attached(item, "Accessible.name")
    if own:
        return own
    for scope in (item, item.parentItem()):
        if scope is None:
            continue
        for inner in descendants(scope):
            words = inner.property("text") if has_text(inner) and inner.isVisible() else ""
            if says_something(words):
                return f"{type_name(item)} on {' '.join(words.split())[:40]}"
    corner = item.mapToScene(QPointF(0, 0))
    return f"{type_name(item)} at {round(corner.x())}, {round(corner.y())}"


def region_changed(before, after, area: QRectF, ratio: float) -> bool:
    """Whether any pixel in the area, and 4 px round it, differs between two pictures of a window."""
    box = area.adjusted(-4, -4, 4, 4)
    rect = QRectF(box.left() * ratio, box.top() * ratio, box.width() * ratio, box.height() * ratio).toAlignedRect()
    rect = rect.intersected(before.rect()).intersected(after.rect())
    return before.copy(rect) != after.copy(rect)


def holds(focus: QQuickItem, item: QQuickItem) -> bool:
    """Whether focus on one item is focus on a control: the control itself, an item inside it, or a parent it fills,
    such as a header that takes the focus with a MouseArea over it. A list with many controls in it isn't."""
    if focus is item:
        return True
    current = focus.parentItem()
    while current is not None:
        if current is item:
            return True
        current = current.parentItem()
    if not related(item, focus):
        return False
    inner = item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))
    outer = focus.mapRectToScene(QRectF(0, 0, focus.width(), focus.height()))
    return all(abs(a - b) <= 2 for a, b in ((inner.left(), outer.left()), (inner.top(), outer.top()),
                                            (inner.right(), outer.right()), (inner.bottom(), outer.bottom())))


def keyboard_check(window: QQuickWindow, where: str, picture: str) -> None:
    """In an open popup: Tab must reach every control, a focused control should look focused, and Escape must close
    the popup. Only controls count, so a popup that only shows information passes."""
    controls = [item for item in descendants(window.contentItem())
                if on_screen(item) and addon_item(item) and clickable(item)]
    if not controls:
        return
    window.requestActivate()
    wait(300)
    ratio = window.devicePixelRatio()
    reached: list[QQuickItem] = []
    focused: list[QQuickItem] = []
    hidden: list[QQuickItem] = []
    # Controls the focus reached while scrolled or clipped out of sight, and controls whose focus ring a clip cuts
    unseen: list[QQuickItem] = []
    cut_rings: list[QQuickItem] = []
    previous_image = window.grabWindow()
    previous_focus: QQuickItem | None = None
    first_focus = None
    for _ in range(len(controls) * 2 + 10):
        QTest.keyClick(window, Qt.Key.Key_Tab)
        wait(120)
        focus = window.activeFocusItem()
        image = window.grabWindow()
        owner = None if focus is None else next((item for item in controls if holds(focus, item)), None)
        # The control that had focus should look different once focus has moved to another one; when focus stays
        # where it was, as with a single control, there's nothing to compare
        if previous_focus is not None and owner is not None and owner is not previous_focus:
            if not region_changed(previous_image, image, previous_focus.mapRectToScene(
                    QRectF(0, 0, previous_focus.width(), previous_focus.height())), ratio):
                hidden.append(previous_focus)
        previous_focus, previous_image = None, image
        if focus is None:
            continue
        focused.append(focus)
        pointer = sip.unwrapinstance(focus)
        if first_focus == pointer:
            break
        first_focus = first_focus or pointer
        if owner is not None:
            if not any(owner is item for item in reached):
                reached.append(owner)
            previous_focus = owner
            # Where the focus landed, once the popup has had its chance to scroll to it
            box = owner.mapRectToScene(QRectF(0, 0, owner.width(), owner.height()))
            room = clip_area(owner, window)
            seen = box.intersected(room)
            if seen.width() * seen.height() < 0.5 * box.width() * box.height():
                if not any(owner is item for item in unseen):
                    unseen.append(owner)
            elif owner.inherits("QQuickControl") and not room.contains(
                    box.adjusted(-FOCUS_RING, -FOCUS_RING, FOCUS_RING, FOCUS_RING)):
                if not any(owner is item for item in cut_rings):
                    cut_rings.append(owner)
    for item in controls:
        if not any(holds(focus, item) for focus in focused):
            area = visible_area(item)
            finding("keyboard", f"{where}: Tab never reaches \u201c{control_label(item)}\u201d", picture=picture,
                    rect=[round(area.left()), round(area.top()), round(area.width()), round(area.height())],
                    text=control_label(item), window=where)
    for item in hidden[:3]:
        area = visible_area(item)
        finding("focus-visible", f"{where}: \u201c{control_label(item)}\u201d shows no sign of having the focus",
                severity="note", picture=picture,
                rect=[round(area.left()), round(area.top()), round(area.width()), round(area.height())],
                text=control_label(item), window=where)
    for item in unseen[:3]:
        area = clip_area(item, window)
        finding("focus-hidden", f"{where}: Tab moves the focus to \u201c{control_label(item)}\u201d, which is scrolled or "
                "cut out of sight", picture=picture,
                rect=[round(area.left()), round(area.top()), round(area.width()), round(area.height())],
                text=control_label(item), window=where)
    for item in cut_rings[:3]:
        area = visible_area(item)
        finding("focus-cut", f"{where}: a clip cuts off part of \u201c{control_label(item)}\u201d's focus ring",
                severity="note", picture=picture,
                rect=[round(area.left()), round(area.top()), round(area.width()), round(area.height())],
                text=control_label(item), window=where)
    if not pinned(widgets[opened]):
        # Escape may first clear a search field or close a list inside the popup, as it should; a user presses it
        # again. The popup has to close within three presses
        for _ in range(3):
            # To the window with the focus, as a key press goes: a list opened from the popup can be a window of its own
            focus_window = app.focusWindow()
            QTest.keyClick(focus_window if isinstance(focus_window, QQuickWindow) else window, Qt.Key.Key_Escape)
            wait(700)
            if not window.isVisible():
                break
        if window.isVisible():
            finding("keyboard", f"{where}: Escape doesn't close the popup, pressed three times", window=where)


def keyboard_open_check(widget: QQuickItem) -> None:
    """With the popup closed and the widget focused, Enter or Space should open it."""
    for window in popup_windows():
        window.hide()
    wait(400)
    for key in (Qt.Key.Key_Return, Qt.Key.Key_Space):
        bar_window.requestActivate()
        wait(200)
        widget.forceActiveFocus()
        QTest.keyClick(bar_window, key)
        wait(1200)
        if popup_windows():
            return
    finding("keyboard-open", "Enter and Space on the focused widget don't open its popup: keyboard users can open "
            "it only through a hotkey, if the widget has one", severity="note")


def reopen_popup(widget: QQuickItem) -> None:
    """The popup open again, as the --full steps start from it."""
    if popup_windows():
        return
    if widget.metaObject().indexOfMethod("togglePopup()") >= 0:
        widget.metaObject().invokeMethod(widget, "togglePopup")
    else:
        popup = next((child for child in widget.findChildren(QObject)
                      if "BackdropPopup" in child.metaObject().className()), None)
        if popup is not None:
            popup.metaObject().invokeMethod(popup, "open")
    for _ in range(40):
        wait(250)
        if popup_windows():
            break


# Keyboard, after the pictures so focus rings don't show in them
if opened and shown and not already:
    for number, window in enumerate(shown, 1):
        if window.isVisible():
            keyboard_check(window, f"popup {number}", f"{name}-popup{'' if len(shown) == 1 else number}.png")
    if not pinned(widgets[opened]):
        keyboard_open_check(widgets[opened])
    reopen_popup(widgets[opened])

# With two bars: a helper each bar runs a copy of, which one shared copy would do
if other_widgets:
    ran = {settings_id for _, _, settings_id in runs}
    bars_of: dict[str, set[str]] = {}
    for number, ref in enumerate(process_objects[:second_bar_processes]):
        process = ref()
        if process is None or sip.isdeleted(process):
            continue
        command = command_text(process.settings["command"])
        if command and (id(process.settings) in ran or (process.settings["active"] and process.settings["interval"])):
            bars_of.setdefault(command, set()).add("1" if number < first_bar_processes else "2")
    for command, owners in sorted(bars_of.items()):
        if {"1", "2"} <= owners:
            finding("per-bar", f"each bar runs its own copy of a helper: {command[:200]}", command=command)

reload_warnings: list[str] = []


def reload_widgets() -> None:
    """Removes the bar's other widgets and makes them all again from their files under the next revision, as YASB
    does after an update, then opens the popup: one popup, no warnings, no helper running twice, and the case's
    expectations still true."""
    global revision, widgets
    for widget in widgets.values():
        if not sip.isdeleted(widget):
            widget.setParentItem(None)
            widget.deleteLater()
    wait(500)
    leftover = len(popup_windows())
    revision += 1
    before = len(messages)
    widgets = add_widgets(bar_window, edge)
    wait(1500)
    widget = widgets[opened]
    if widget.metaObject().indexOfMethod("togglePopup()") >= 0:
        widget.metaObject().invokeMethod(widget, "togglePopup")
    else:
        popup = next((child for child in widget.findChildren(QObject)
                      if "BackdropPopup" in child.metaObject().className()), None)
        if popup is not None:
            popup.metaObject().invokeMethod(popup, "open")
    wait(int(case.get("wait", 4000)))
    # A slow PC can take longer to open it again, as it can the first time
    for _ in range(40):
        if popup_windows():
            break
        wait(250)
    run_actions()
    count = len(popup_windows())
    if count != 1:
        finding("reload", f"after reloading, {count} windows showed, not 1 ({window_names(popup_windows())})"
                + (f", {leftover} of them left from before" if leftover else ""))
    reload_warnings.extend(message for message in messages[before:] if unexpected(message))
    for message in reload_warnings:
        finding("reload", f"after reloading: {message}", warning=message)
    if not other_widgets:
        running: Counter = Counter(command_text(process.settings["command"]) for process in live_processes()
                                   if process.property("running"))
        for command, times in running.items():
            if command and times > 1:
                finding("reload", f"after reloading, {times} copies of a helper run at once: {command[:200]}")
    for check in case.get("expect", []):
        target = widgets[check["widget"]]
        expression = QQmlExpression(engine.contextForObject(target), target, check["eval"])
        value, _ = expression.evaluate()
        if expression.hasError() or value != check["equals"]:
            finding("reload", f"after reloading, {check['eval']} is {value!r}, not {check['equals']!r}",
                    check=check["eval"])


# With --full, after the pictures: click the widget with its popup open, which should close it, and again, which
# should open it once; then remove the widget, as YASB does when it reloads one, which should leave nothing behind
removal_warnings: list[str] = []
if args.full and opened and shown and not already and pinned(widgets[opened]):
    finding("skipped", "the popup is pinned open, as while changes wait to be saved, so the --full steps were "
            "skipped", severity="note")
elif args.full and opened and shown and not already:
    widget = widgets[opened]
    click_widget(widget)
    wait(700)
    if popup_windows():
        finding("reopen", "clicking the widget with its popup open didn't close it: the popup closed and opened "
                "again, or stayed open")
        if widget.metaObject().indexOfMethod("togglePopup()") >= 0:
            widget.metaObject().invokeMethod(widget, "togglePopup")
            wait(700)
    if not popup_windows():
        measure_idle()
    click_widget(widget)
    wait(1500)
    count = len(popup_windows())
    if count != 1:
        finding("reopen", f"clicking the widget again showed {count} popups, not 1")
    if not popup_windows():
        if widget.metaObject().indexOfMethod("togglePopup()") >= 0:
            widget.metaObject().invokeMethod(widget, "togglePopup")
            wait(1500)
    if popup_windows():
        before = len(messages)
        widget.setParentItem(None)
        widget.deleteLater()
        wait(800)
        left = popup_windows()
        if left:
            finding("left-behind", f"removing the widget left {len(left)} window{'s' if len(left) > 1 else ''} on the "
                    "screen")
        removal_warnings = [message for message in messages[before:] if unexpected(message)]
        for message in removal_warnings:
            finding("left-behind", f"removing the widget logged: {message}", warning=message)
        reload_widgets()
if args.baseline:
    for picture in report["pictures"]:
        difference = compare(picture)
        if difference:
            report.setdefault("changed", []).append(difference)
            finding("changed", f"{picture} changed from the baseline: {difference['change']}", severity="change",
                    picture=picture, **difference)

report["warnings"] = [message for message in messages if names_addon(message)
                      and message not in removal_warnings and message not in reload_warnings]
allowed = [re.compile(pattern) for pattern in case.get("allow", [])]
for message in report["warnings"]:
    if not any(pattern.search(message) for pattern in allowed):
        finding("qml-warning", f"warning: {message}", warning=message)
report["blocked"] = sorted(set(blocked))
for url in report["blocked"]:
    finding("network", f"blocked a request to {url}", url=url)
# Files the addons wrote into their own folders, which the next update replaces
for addon_id, folder in folders.items():
    now = snapshot(folder)
    for relative in sorted(set(now) | set(installed[addon_id])):
        if now.get(relative) != installed[addon_id].get(relative):
            change = "deleted" if relative not in now else "created" if relative not in installed[addon_id] else "changed"
            finding("data-in-addon", f"{addon_id} {change} {relative} in its own folder", addon=addon_id,
                    file=relative, change=change)
# Files written in %LOCALAPPDATA%\YASB outside every addon's DataFolder, which another addon can use too
yasb_local_now = snapshot(yasb_local) if yasb_local.is_dir() else {}
for relative in sorted(set(yasb_local_now) | set(yasb_local_before)):
    parts = relative.split("/")
    if yasb_local_now.get(relative) == yasb_local_before.get(relative) or (
            len(parts) > 2 and parts[0] == "data" and parts[1] in folders):
        continue
    change = ("deleted" if relative not in yasb_local_now else "created" if relative not in yasb_local_before
              else "changed")
    finding("data-in-addon", f"{change} %LOCALAPPDATA%\\YASB\\{relative.replace('/', chr(92))}, outside the addon's "
            "DataFolder", file=relative, change=change)

mark_pictures()
report["failures"] = failures
report["notes"] = notes
report["findings"] = found
report["situation"] = case.get("situation", "")
# Toasts and sounds the addon asked for, which were kept from the user's PC
report["notified"] = notified
report["conditions"] = {"theme": theme_id, "scheme": case.get("scheme", "dark"), "edge": edge,
                        "scale": case.get("scale", 1), "revision": case_revision, "accent": case.get("accent", "#0078D4"),
                        "screen": case.get("screen"), "bars": int(case.get("bars", 1)), "full": args.full,
                        "on_screen": not offscreen, "baseline": bool(args.baseline)}
(out / f"{name}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

for window in app.topLevelWindows():
    window.hide()
if not offscreen:
    QCursor.setPos(pointer_was)
shutil.rmtree(root, ignore_errors=True)
print(json.dumps({"name": name, "failures": len(failures)}), flush=True)
# Straight out: Qt's teardown at interpreter exit sometimes crashes, after the report is already written
os._exit(1 if failures else 0)
