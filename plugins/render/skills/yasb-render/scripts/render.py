"""Renders YASB 3 addons under chosen conditions, and reports what it saw.

    python render.py --yasb <YASB checkout or install folder> --case <case.json> --out <folder>

A case is a JSON file. Paths in it are relative to the case file. Every key but "name" and "addons" is optional:

    {
      "name": "drives-no-lhm",                         names the pictures and the report
      "addons": {"john.drives": "../my-drives"},       addon id: its folder; a theme or layout by its manifest type
      "widgets": ["john.drives"],                      the widgets on the bar, in order
      "theme": "default",                              "default" for YASB's own, or an installed theme's id
      "scheme": "dark",                                "dark" or "light"
      "edge": "top",                                   "top", "bottom", "left" or "right"
      "scale": 1.0,                                    the display scale, such as 1.5
      "revision": 1,                                   load each file under ?revision=N, as YASB does after a change
      "open": "john.drives",                           the widget whose popup to open
      "settings": {"john.drives": {"lhmUrl": "..."}},  set on a widget's settings before it's completed
      "replace": {"john.drives/drives.ps1": "fakes/drives.ps1"},  an addon's file swapped for a fake
      "files": {"local/YASB/data/x/y.json": "fixtures/y.json"},   files written under the temporary root
      "env": {"TOKEN": "fake"},                        environment variables, as YASB's .env would set them
      "serve": [{"port": 18085, "status": 200, "routes": {"/data.json": "fixtures/lhm.json"}}],
      "wait": 4000,                                    milliseconds to wait after opening the popup
      "actions": [{"widget": "john.prefs", "eval": "setValue(entries[0], true)"}],  run after opening, before pictures
      "expect": [{"widget": "john.drives", "eval": "cards.children.length > 0", "equals": true}],
      "allow": ["can't be read"]                       warnings the case expects, as regular expressions
    }

Requests to anywhere but this PC (127.0.0.1, localhost) are turned away and fail the case, so an addon can't reach
a real service with a fake token.

It lays out a temporary config folder and %LOCALAPPDATA%, so nothing of the user's is read or written. It starts Qt as
YASB does, with the FluentWinUI3 style, puts a stand-in bar at the screen edge and opens the popup. The bar and the
popup are real windows, so they show for a moment. A real BarBase needs YASB's Python side, so each widget's
`required property BarBase bar` becomes an Item with the theme and edge, in a row or column.

The report, <name>.json in the out folder, lists the pictures, the QML warnings that name an addon's file, the popup's
place, and failed checks. The exit code is 1 when a check failed.
"""

import argparse
import http.server
import json
import os
import re
import shutil
import sys
import tempfile
import threading
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
parser.add_argument("--yasb", required=True, help="YASB's repository with its packages installed, or its install folder")
parser.add_argument("--case", required=True, help="the case file")
parser.add_argument("--out", required=True, help="the folder for the pictures and the report")
args = parser.parse_args()

case_file = Path(args.case).resolve()
case = json.loads(case_file.read_text(encoding="utf-8"))
base = case_file.parent
out = Path(args.out).resolve()
out.mkdir(parents=True, exist_ok=True)
name = case["name"]

root = Path(tempfile.mkdtemp(prefix="yasb-render-"))
config = root / "config"
local = root / "local"
config.mkdir()
local.mkdir()
os.environ["YASB_CONFIG_HOME"] = str(config)
os.environ["LOCALAPPDATA"] = str(local)
os.environ["QT_SCALE_FACTOR"] = str(case.get("scale", 1))
os.environ.update({key: str(value) for key, value in case.get("env", {}).items()})

yasb = Path(args.yasb).resolve()
sys.path.insert(0, str(yasb / "src" if (yasb / "src").is_dir() else yasb))

from PyQt6.QtCore import QEventLoop, QObject, QPointF, QRect, Qt, QTimer, QUrl, qInstallMessageHandler  # noqa: E402
from PyQt6.QtGui import QGuiApplication  # noqa: E402
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkRequest  # noqa: E402
from PyQt6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression, QQmlNetworkAccessManagerFactory  # noqa: E402
from PyQt6.QtQuick import QQuickItem, QQuickWindow  # noqa: E402

from core.qml_types import register_qml_types  # noqa: E402  # type: ignore
from settings import QML_IMPORT_PATH  # noqa: E402  # type: ignore

KIND_FOLDERS = {"widget": "widgets", "theme": "themes", "layout": "layouts"}
messages: list[str] = []
failures: list[str] = []


def install(addon_id: str, source: Path) -> Path:
    """Copies an addon as yasbc would: without files and folders whose names start with a dot."""
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8-sig"))
    target = config / KIND_FOLDERS[manifest.get("type", "widget")] / addon_id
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
    shutil.copyfile(base / fake, folders[addon_id] / relative)
for target, source in case.get("files", {}).items():
    path = root / target
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(base / source, path)


class Fake(http.server.BaseHTTPRequestHandler):
    """Answers every request on its port with the file for its path, or the server's "default" route."""

    server_version = "yasb-render"

    def answer(self) -> None:
        server = self.server
        path = self.path.split("?", 1)[0]
        file = server.routes.get(path, server.routes.get("default"))  # type: ignore[attr-defined]
        body = (base / file).read_bytes() if file else b"{}"
        self.send_response(server.status)  # type: ignore[attr-defined]
        self.send_header("Content-Type", "application/json")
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
    threading.Thread(target=server.serve_forever, daemon=True).start()


def on_message(_mode: object, context: object, message: str) -> None:
    where = getattr(context, "file", None) or ""
    messages.append(f"{where}:{getattr(context, 'line', 0)}: {message}" if where else message)


qInstallMessageHandler(on_message)
app = QGuiApplication(["render", "-style", "FluentWinUI3"])
app.styleHints().setColorScheme(Qt.ColorScheme.Dark if case.get("scheme", "dark") == "dark" else Qt.ColorScheme.Light)
register_qml_types()
engine = QQmlEngine()
blocked: list[str] = []
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class LocalOnly(QNetworkAccessManager):
    """Sends a request for anywhere but this PC to a closed local port instead, and notes it."""

    def createRequest(self, operation, request, data=None):  # noqa: N802
        url = request.url()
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
        if meta.indexOfProperty("truncated") >= 0 and item.property("truncated") and item.property("text"):
            if not has_tooltip(item):
                problems.append({"kind": "cut off", "text": item.property("text"), "at": spot})
        elif meta.indexOfProperty("checkable") >= 0 and meta.indexOfProperty("pressed") >= 0 \
                and not says_something(item.property("text")):
            # A button with only an icon says what it does on hover; a check box or switch sits by its own label,
            # so a name for screen readers is enough
            if item.property("checkable"):
                if not attached(item, "Accessible.name") and not has_tooltip(item, 1):
                    problems.append({"kind": "unnamed toggle", "text": meta.className(), "at": spot})
            elif not has_tooltip(item, 1):
                problems.append({"kind": "icon button", "text": attached(item, "Accessible.name") or meta.className(),
                                 "at": spot})
    return problems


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
            if not target.setProperty(key, value):
                failures.append(f"{path.name} has no setting {key}")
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
theme = create(config / "DefaultTheme.qml" if theme_id == "default" else main_file(folders[theme_id], theme_id), {})
bar_window = create(config / "StandInBar.qml", {"theme": theme, "edge": edge})
bar = bar_window.findChild(QQuickItem, "bar")
holder = bar_window.findChild(QQuickItem, "column" if vertical else "row")

widgets: dict[str, QObject] = {}
for addon_id in case.get("widgets", []):
    widget = create(main_file(folders[addon_id], addon_id), {"bar": bar}, case.get("settings", {}).get(addon_id))
    widget.setParentItem(holder)
    # A real bar gives each widget its full thickness, which is where a widget places its popup from
    if vertical:
        widget.setWidth(bar_window.property("thickness"))
    else:
        widget.setHeight(bar_window.property("thickness"))
    widgets[addon_id] = widget
wait(1500)
bar_window.grabWindow().save(str(out / f"{name}-bar.png"))

report: dict = {"name": name, "pictures": [f"{name}-bar.png"]}
opened = case.get("open")
if opened:
    widget = widgets[opened]
    already = [window for window in app.topLevelWindows()
               if window.isVisible() and isinstance(window, QQuickWindow) and window is not bar_window]
    if already:
        report["opened_itself"] = True
    elif widget.metaObject().indexOfMethod("togglePopup()") >= 0:
        widget.metaObject().invokeMethod(widget, "togglePopup")
    else:
        popup = next((child for child in widget.findChildren(QObject)
                      if "BackdropPopup" in child.metaObject().className()), None)
        if popup is None:
            failures.append(f"{opened} has no togglePopup() and no BackdropPopup")
        else:
            popup.metaObject().invokeMethod(popup, "open")
    wait(int(case.get("wait", 4000)))
    for action in case.get("actions", []):
        target = widgets[action["widget"]]
        expression = QQmlExpression(engine.contextForObject(target), target, action["eval"])
        expression.evaluate()
        if expression.hasError():
            failures.append(f"action {action['eval']}: {expression.error().toString()}")
    if case.get("actions"):
        wait(800)
    shown = [window for window in app.topLevelWindows()
             if window.isVisible() and isinstance(window, QQuickWindow) and window is not bar_window]
    if not shown:
        failures.append(f"{opened}'s popup didn't open")
    for number, window in enumerate(shown, 1):
        picture = f"{name}-popup{'' if len(shown) == 1 else number}.png"
        for problem in design_problems(window):
            report.setdefault("design", []).append(problem)
            if problem["kind"] == "cut off":
                failures.append(f"popup {number} cuts off \"{problem['text']}\" at {problem['at']} with no tooltip")
            elif problem["kind"] == "icon button":
                failures.append(f"popup {number} has an icon-only button \"{problem['text']}\" at {problem['at']} "
                                "with no tooltip")
            else:
                failures.append(f"popup {number} has a {problem['text']} at {problem['at']} with no text, tooltip "
                                "or Accessible.name")
        image = window.grabWindow()
        image.save(str(out / picture))
        report["pictures"].append(picture)
        # The window is larger than the popup, with a clear margin, so the popup is where the pixels are
        visible = visible_rect(image, window.devicePixelRatio()).translated(window.geometry().topLeft())
        report.setdefault("popups", []).append({"x": visible.x(), "y": visible.y(), "width": visible.width(),
                                                "height": visible.height()})
        spot = widgets[opened].mapToGlobal(QPointF(0, 0))
        report["bar"] = {"window": [bar_window.x(), bar_window.y(), bar_window.width(), bar_window.height()],
                         "widget": [round(spot.x()), round(spot.y()), widgets[opened].width(),
                                    widgets[opened].height()]}
        if visible.isEmpty():
            failures.append(f"popup {number} shows nothing")
        elif not window.screen().geometry().contains(visible):
            failures.append(f"popup {number} at {visible.x()},{visible.y()} {visible.width()}x{visible.height()} "
                            "leaves the screen")
        elif visible.intersects(bar_window.geometry()):
            failures.append(f"popup {number} covers the bar")

for check in case.get("expect", []):
    widget = widgets[check["widget"]]
    expression = QQmlExpression(engine.contextForObject(widget), widget, check["eval"])
    value, undefined = expression.evaluate()
    if expression.hasError():
        failures.append(f"{check['eval']}: {expression.error().toString()}")
    elif value != check["equals"]:
        failures.append(f"{check['eval']} is {value!r}, not {check['equals']!r}")

addon_paths = [str(folder) for folder in folders.values()] + [QUrl.fromLocalFile(str(f)).toString()
                                                              for f in folders.values()]
report["warnings"] = [message for message in messages if any(path in message for path in addon_paths)]
allowed = [re.compile(pattern) for pattern in case.get("allow", [])]
failures.extend(f"warning: {message}" for message in report["warnings"]
                if not any(pattern.search(message) for pattern in allowed))
report["blocked"] = sorted(set(blocked))
failures.extend(f"blocked a request to {url}" for url in report["blocked"])
report["failures"] = failures
(out / f"{name}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

for window in app.topLevelWindows():
    window.hide()
shutil.rmtree(root, ignore_errors=True)
print(json.dumps({"name": name, "failures": len(failures)}), flush=True)
# Straight out: Qt's teardown at interpreter exit sometimes crashes, after the report is already written
os._exit(1 if failures else 0)
