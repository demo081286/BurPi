import QtQuick 2.6
import Sailfish.Silica 1.0
import "../js/state.js" as State
import "../js/strings.js" as Strings

CoverBackground {
    id: cover

    readonly property var snapshot: app.monitor.failures < 3 ? app.monitor.snapshot : null
    readonly property var kettle: snapshot ? State.kettle(snapshot) : null

    Image {
        anchors {
            top: parent.top
            topMargin: Theme.paddingLarge
            horizontalCenter: parent.horizontalCenter
        }
        source: Qt.resolvedUrl("../images/logo.png")
        width: cover.kettle ? Theme.iconSizeMedium : Theme.iconSizeLarge
        height: width
        sourceSize.width: width
    }

    Column {
        width: parent.width - 2 * Theme.paddingMedium
        anchors.centerIn: parent

        Label {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            visible: cover.kettle !== null
            font.pixelSize: Theme.fontSizeHuge
            text: cover.kettle ? State.degrees(cover.kettle.temp, cover.snapshot.temp_unit) : ""
        }
        Label {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            visible: text !== ""
            font.pixelSize: Theme.fontSizeSmall
            color: Theme.secondaryColor
            text: cover.kettle && cover.kettle.mode === "auto" && cover.kettle.target !== null
                ? "→ " + State.degrees(cover.kettle.target, cover.snapshot.temp_unit) : ""
        }
        Label {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            maximumLineCount: 2
            truncationMode: TruncationMode.Elide
            textFormat: Text.PlainText
            font.pixelSize: Theme.fontSizeSmall
            text: !cover.kettle ? "BurPi" : State.brewing(cover.snapshot) ? State.stepName(cover.snapshot)
                : app.monitor.busy ? "" : Strings.t("ready")
        }
    }
}
