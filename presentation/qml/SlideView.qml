import QtQuick 2.15

Item {
    id: root
    property var adapter: slideAdapter

    width: 1920
    height: 1080

    readonly property real scaleFactor: Math.min(width / 1920.0, height / 1080.0)
    readonly property bool showPixmap: adapter !== null && adapter.slideImage !== ""

    // Pixmap bridge — full pre-rendered composition (background + wallpaper
    // + title + body). Used for every slide that originates from a
    // ManualSlide, so QML renders exactly what SlideRenderer produced for
    // the Preview and Live Monitor.
    Image {
        anchors.fill: parent
        visible: root.showPixmap
        source: root.showPixmap ? adapter.slideImage : ""
        fillMode: Image.PreserveAspectFit
        smooth: true
        asynchronous: false
        cache: false
    }

    // Background-only path — visible when no pixmap (wallpaper-only state
    // or empty)
    Rectangle {
        anchors.fill: parent
        visible: !root.showPixmap
        color: adapter ? adapter.backgroundColor : "#0b0d10"
    }

    Image {
        anchors.fill: parent
        visible: !root.showPixmap && adapter && adapter.backgroundImage !== ""
        source: (adapter && adapter.backgroundImage) || ""
        fillMode: {
            if (!adapter) return Image.PreserveAspectCrop
            switch (adapter.backgroundFit) {
            case "contain": return Image.PreserveAspectFit
            case "stretch": return Image.Stretch
            default:        return Image.PreserveAspectCrop
            }
        }
        asynchronous: true
        cache: true
    }

    Rectangle {
        anchors.fill: parent
        visible: !root.showPixmap && adapter && adapter.backgroundOverlayOpacity > 0
        color: "#000000"
        opacity: adapter ? adapter.backgroundOverlayOpacity : 0.0
    }

    // Placeholder — only visible when there is no pixmap, no wallpaper,
    // and diagnostics are enabled (preview). Projector suppresses it.
    Text {
        anchors.centerIn: parent
        visible: !adapter
                 || (!root.showPixmap
                     && !adapter.hasBackground
                     && adapter.showDiagnostics)
        text: "(no slide)"
        color: "#666666"
        font.pixelSize: 24 * root.scaleFactor
        font.italic: true
    }

    // Overflow warning banner (preview only)
    Rectangle {
        visible: adapter && adapter.showDiagnostics && !adapter.fits
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: 44 * root.scaleFactor
        color: "#7a2e16"
        Text {
            anchors.fill: parent
            anchors.margins: 6 * root.scaleFactor
            text: adapter ? (adapter.warning || "Content exceeds the body area.") : ""
            color: "white"
            font.pixelSize: 14 * root.scaleFactor
            wrapMode: Text.WordWrap
            verticalAlignment: Text.AlignVCenter
        }
    }

    // Fade-in on every adapter update
    opacity: 1.0
    Behavior on opacity {
        NumberAnimation { duration: 400; easing.type: Easing.InOutQuad }
    }
    Connections {
        target: adapter
        function onChanged() {
            root.opacity = 0.0
            Qt.callLater(() => { root.opacity = 1.0 })
        }
    }
}