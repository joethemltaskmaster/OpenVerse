import QtQuick 2.15

Item {
    id: root
    property var adapter: slideAdapter
    focus: true

    width: 1920
    height: 1080

    readonly property real scaleFactor: Math.min(width / 1920.0, height / 1080.0)

    Rectangle {
        anchors.fill: parent
        color: adapter ? adapter.backgroundColor : "#0b0d10"
    }

    Image {
        anchors.fill: parent
        visible: adapter && adapter.backgroundImage !== ""
        source: adapter ? adapter.backgroundImage : ""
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
        visible: adapter && adapter.backgroundOverlayOpacity > 0
        color: "#000000"
        opacity: adapter ? adapter.backgroundOverlayOpacity : 0.0
    }

        Keys.onPressed: (event) => {
        if (event.key === Qt.Key_Left) {
            root.navigatePrevious()
            event.accepted = true
        } else if (event.key === Qt.Key_Right) {
            root.navigateNext()
            event.accepted = true
        } else if (event.key === Qt.Key_Escape) {
            event.accepted = false   // let Python handle it
        }
    }

    Text {
        id: titleText
        anchors.horizontalCenter: parent.horizontalCenter
        y: 33 * root.scaleFactor
        visible: adapter && adapter.title !== ""
        text: adapter ? adapter.title : ""
        color: adapter ? adapter.accentColor : "#d8c48a"
        font.family: adapter ? adapter.fontFamily : "Georgia"
        font.pixelSize: 28 * root.scaleFactor
        font.letterSpacing: 3 * root.scaleFactor
        horizontalAlignment: Text.AlignHCenter
    }

    Item {
        id: bodyRegion
        x: adapter
           ? (1920 * adapter.bodyXFraction + adapter.marginLeft) * root.scaleFactor
           : 0
        y: adapter
           ? (1080 * adapter.bodyYFraction + adapter.marginTop) * root.scaleFactor
           : 0
        width: adapter
             ? (1920 * adapter.bodyWidthFraction
                - adapter.marginLeft - adapter.marginRight) * root.scaleFactor
             : 0
        height: adapter
              ? (1080 * adapter.bodyHeightFraction
                 - adapter.marginTop - adapter.marginBottom) * root.scaleFactor
              : 0

        Image {
            anchors.centerIn: parent
            visible: adapter
                  && (adapter.kind === "image" || adapter.kind === "pdf_page")
                  && adapter.imagePath !== ""
            source: adapter ? adapter.imagePath : ""
            width: parent.width
            height: parent.height
            fillMode: (adapter && adapter.imageFit === "cover")
                      ? Image.PreserveAspectCrop
                      : Image.PreserveAspectFit
            asynchronous: true
        }

        Column {
            id: textColumn
            width: parent.width
            visible: adapter && adapter.kind === "text"

            Repeater {
                model: adapter ? adapter.paragraphs : []

                delegate: Item {
                    width: textColumn.width
                    height: spacerItem.height + textItem.implicitHeight

                    Rectangle {
                        id: spacerItem
                        width: 1
                        height: index > 0
                              ? (modelData.spacingAbove || 0) * root.scaleFactor
                              : 0
                        color: "transparent"
                    }

                    Text {
                        id: textItem
                        y: spacerItem.height
                        width: parent.width
                        text: modelData.text || ""
                        color: adapter ? adapter.foregroundColor : "#f4f1ea"
                        font.family: adapter ? adapter.fontFamily : "Georgia"
                        font.pixelSize: adapter
                                      ? adapter.effectivePixelSize * root.scaleFactor
                                      : 48
                        font.weight: adapter ? adapter.fontWeight : 400
                        wrapMode: {
                            if (!adapter || !adapter.wordWrap) return Text.NoWrap
                            if (adapter.breakLongWords)      return Text.WrapAnywhere
                            return Text.WordWrap
                        }
                        horizontalAlignment: adapter
                                           ? adapter.horizontalAlignment
                                           : Text.AlignHCenter
                        lineHeight: adapter ? adapter.lineLeading : 1.0
                        lineHeightMode: Text.ProportionalHeight
                    }
                }
            }
        }
    }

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
            text: adapter
                  ? (adapter.warning || "Content exceeds the body area.")
                  : ""
            color: "white"
            font.pixelSize: 14 * root.scaleFactor
            wrapMode: Text.WordWrap
            verticalAlignment: Text.AlignVCenter
        }
    }

    opacity: 1.0
    Connections {
        target: adapter
        function onChanged() {
            root.opacity = 0.0
            fadeInAnimation.start()
        }
    }
    NumberAnimation {
        id: fadeInAnimation
        target: root
        property: "opacity"
        to: 1.0
        duration: 400
        easing.type: Easing.InOutQuad
    }

    Text {
        anchors.centerIn: parent
        visible: !adapter
                 || (!adapter.hasSlide
                     && !adapter.hasBackground
                     && adapter.showDiagnostics)
        text: "(no slide)"
        color: "#666666"
        font.pixelSize: 24 * root.scaleFactor
        font.italic: true
    }
}