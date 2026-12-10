import QtQuick
import QtQuick.Controls
import Yasb.Bar

// Fails each of render.py's checks on purpose: faint text, text cut off without a tooltip, an icon-only button
// without a tooltip, a check box without a name, and a request to a real address
Item {
    id: root

    required property BarBase bar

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
    }

    Window {
        id: popup

        flags: Qt.FramelessWindowHint | Qt.Tool
        x: 100
        y: 100
        width: 220
        height: 160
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
    }
}
