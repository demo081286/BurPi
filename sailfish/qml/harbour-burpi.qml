import QtQuick 2.6
import Sailfish.Silica 1.0
import Nemo.Configuration 1.0
import Nemo.KeepAlive 1.2
import Nemo.Notifications 1.0
import "pages"
import "cover"
import "js/strings.js" as Strings

ApplicationWindow {
    id: app

    // The BurPi used last, as a base URL ("http://192.168.1.50:8080/").
    property alias lastUrl: lastUrlSetting.value
    // Its state while it is open; also shown on the cover.
    property alias monitor: burpiMonitor
    readonly property bool inFront: Qt.application.state === Qt.ApplicationActive

    initialPage: Component { ConnectPage {} }
    cover: Component { CoverPage {} }
    allowedOrientations: Orientation.All

    onInFrontChanged: if (inFront) clearAlerts()

    property var _alerts: []

    function notify(title, text) {
        var n = notification.createObject(app, {
            "summary": title, "body": text, "previewSummary": title, "previewBody": text
        })
        n.publish()
        _alerts.push(n)
    }

    function clearAlerts() {
        var old = _alerts
        _alerts = []
        old.forEach(function (n) { n.close(); n.destroy() })
    }

    ConfigurationValue {
        id: lastUrlSetting
        key: "/apps/harbour-burpi/last_url"
        defaultValue: ""
    }

    Monitor {
        id: burpiMonitor
        inFront: app.inFront
        // In front, the page itself shows the alert and plays its chime.
        onAlert: if (!app.inFront) app.notify(title, text)
    }

    // While BurPi heats: don't let the phone sleep, so alerts arrive on time...
    KeepAlive { enabled: burpiMonitor.busy }
    // ...and keep the screen on while the app is in front.
    DisplayBlanking { preventBlanking: burpiMonitor.busy && app.inFront }

    Component {
        id: notification

        Notification {
            appName: "BurPi"
            appIcon: "harbour-burpi"
            urgency: Notification.Critical
            soundName: "message-new-instant"
            remoteActions: [{ "name": "default" }]
            onClicked: app.activate()
        }
    }
}
