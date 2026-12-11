import QtQuick
import QtQuick.Controls
import Yasb
import Yasb.Bar

// Fails each of render.py's checks on purpose: faint text, text cut off without a tooltip, an icon-only button
// without a tooltip, a check box without a name, a request to a real address, a file written into its own folder,
// a helper each bar runs its own copy of, and, with --full, a click that doesn't close its popup, a popup left on
// the screen when it's removed, and a timer and a helper running while the popup is closed
Item {
    id: root

    required property BarBase bar

    // Made with the bar as its parent, not the widget, so nothing removes it with the widget, as a window kept in a
    // shared singleton stays: --full finds it left on the screen. Without a parent, QML's garbage collector could
    // free it once the widget is gone, sooner or later depending on what else the widget holds
    property Window popup: null

    function togglePopup() {
        popup.visible = !popup.visible
    }

    implicitWidth: label.implicitWidth
    implicitHeight: 20

    Text {
        id: label
        text: "Checks"
        color: root.bar.theme.colors.text
    }

    Component.onCompleted: {
        const request = new XMLHttpRequest()
        request.open("GET", "https://example.com/render-self-test")
        request.send()
        FileStore.write(Qt.resolvedUrl("notes.json"), "{}")
        popup = popupComponent.createObject(root.bar)
    }

    // Run while nobody looks, by each bar: --full finds both, and two bars find a copy each
    Process {
        command: "echo yasb-uxlint"
        interval: 2000
    }

    Timer {
        interval: 200
        repeat: true
        running: true
    }

    // Moves a label 800 ms after the popup shows: a layout jump
    Timer {
        interval: 800
        running: root.popup !== null && root.popup.visible
        onTriggered: root.popup.moved = true
    }

    Component {
        id: popupComponent

        Window {
            id: popupWindow

            flags: Qt.FramelessWindowHint | Qt.Tool
            x: 100
            y: 100
            width: 220
            height: 200
            color: "#ffffff"

            Text {
                objectName: "faint"
                x: 10
                y: 10
                text: "Faint text"
                color: "#bbbbbb"
            }

            Text {
                x: 10
                y: 40
                width: 60
                text: "A name far too long for its space"
                elide: Text.ElideRight
                color: "#000000"
            }

            Button {
                x: 10
                y: 70
                text: ""
                Accessible.name: "Refresh"
            }

            CheckBox {
                x: 10
                y: 115
            }

            Text {
                x: 120
                y: 10
                text: "Readable"
                color: "#000000"
            }

            property bool moved: false

            // Two 16 px click targets, too close together
            MouseArea {
                x: 150
                y: 40
                width: 16
                height: 16
            }

            MouseArea {
                x: 170
                y: 40
                width: 16
                height: 16
            }

            Text {
                x: 150
                y: 70
                text: "Tiny"
                font.pixelSize: 9
                color: "#000000"
            }

            Text {
                x: 150
                y: popupWindow.moved ? 118 : 100
                text: "Moves"
                color: "#000000"
            }

            // Neither elided nor wrapped, and too wide for its box: it runs over the next label
            Text {
                x: 10
                y: 140
                width: 40
                text: "Spills over its neighbour"
                color: "#000000"
            }

            Text {
                x: 120
                y: 140
                text: "Next"
                color: "#000000"
            }

            // A box that clips, which the button fills: the clip cuts the button's focus ring
            Item {
                x: 120
                y: 165
                width: 90
                height: 28
                clip: true

                Button {
                    width: 90
                    height: 28
                    text: "Clipped"
                }
            }

            // A list that clips, with a button below its edge: Tab reaches it out of sight, as nothing scrolls to it
            Item {
                x: 10
                y: 165
                width: 100
                height: 28
                clip: true

                Button {
                    y: 40
                    width: 100
                    height: 28
                    text: "Out of sight"
                }
            }
        }
    }
}
