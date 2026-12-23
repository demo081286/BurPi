import QtQuick 2.6
import Sailfish.Silica 1.0
import Sailfish.WebEngine 1.0
import Sailfish.WebView 1.0
import harbour.burpi 1.0
import "../js/address.js" as Address
import "../js/page.js" as PageScript
import "../js/strings.js" as Strings

// Shows BurPi's own web UI, served by the Pi, so the app always has the same features and
// languages as the BurPi it talks to.
WebViewPage {
    id: page

    property string base // "http://192.168.1.50:8080/"
    readonly property bool unreachable: app.monitor.failures >= 3
    property bool _wasUnreachable

    allowedOrientations: Orientation.All

    Component.onCompleted: {
        app.monitor.url = base
        web.url = base
        if (WebEngine.isInitialized()) applySettings() // the second BurPi opened in one run
    }

    onUnreachableChanged: {
        if (unreachable) {
            _wasUnreachable = true
        } else if (_wasUnreachable && app.monitor.failures === 0) {
            _wasUnreachable = false
            web.url = base // the page may have ended up on an error screen
        }
    }

    function openOutside(url) {
        if (/^https?:\/\//.test(url)) Qt.openUrlExternally(url)
    }

    Rectangle {
        anchors.fill: parent
        color: "#0e1014" // the web UI's own background
    }

    WebView {
        id: web

        anchors {
            fill: parent
            // Keep the STOP button in BurPi's top bar clear of a camera cutout.
            topMargin: page.orientation === Orientation.Portrait && Screen.hasCutouts
                ? Screen.topCutout.y + Screen.topCutout.height : 0
        }

        onLoadedChanged: if (loaded) runJavaScript(PageScript.SCRIPT)

        onTitleChanged: {
            var link = PageScript.linkIn(title)
            if (link) page.openOutside(link)
            var file = PageScript.downloadIn(title)
            // Only from this BurPi, never from another address.
            if (file && Address.navigation(page.base, file) === "stay") downloader.download(file)
        }

        onUrlChanged: {
            var where = Address.navigation(page.base, url)
            if (where === "follow") {
                page.base = Address.parse(url).base
                app.lastUrl = page.base
                app.monitor.url = page.base
            } else if (where === "external") {
                var outside = String(url)
                stop()
                url = page.base
                page.openOutside(outside)
            }
        }
    }

    // Brew log downloads go to the phone's Downloads folder.
    Downloader {
        id: downloader
        onSaved: app.notify(Strings.t("downloaded"), name)
        onFailed: app.notify(Strings.t("download_failed"), name)
    }

    Connections {
        target: WebEngineSettings
        onInitialized: page.applySettings()
    }

    function applySettings() {
        // Let the alert chime play without a tap first.
        WebEngineSettings.setPreference("media.autoplay.default", 0)
        WebEngineSettings.setPreference("media.autoplay.blocking_policy", 0)
    }

    Rectangle {
        anchors.fill: parent
        visible: page.unreachable
        color: "#0e1014"

        MouseArea { anchors.fill: parent }

        Column {
            x: Theme.horizontalPageMargin
            width: parent.width - 2 * x
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.paddingLarge

            Label {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                font.pixelSize: Theme.fontSizeExtraLarge
                color: "white"
                text: Strings.t("error_title")
            }
            Label {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                color: "#b8bcc6"
                text: Strings.t("error_text", Address.display(page.base))
            }
            BusyIndicator {
                anchors.horizontalCenter: parent.horizontalCenter
                running: page.unreachable
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: Strings.t("retry")
                onClicked: app.monitor.poll()
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: Strings.t("choose_other")
                onClicked: pageStack.pop()
            }
        }
    }
}
