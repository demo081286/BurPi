import QtQuick 2.6
import "js/state.js" as State

// Asks BurPi for its state every few seconds. The web page can't do this job: Sailfish pauses it
// when the app is in the background, which is exactly when alerts matter.
Item {
    id: monitor

    property string url // base URL, or "" while no BurPi is open
    property bool inFront
    property var snapshot: null
    property bool busy: false
    // Consecutive polls without an answer.
    property int failures: 0

    signal alert(string title, string text)
    signal answered()

    property int _lastEventId: -1
    property int _request: 0
    property var _xhr: null
    property real _lastAnswer: 0

    onUrlChanged: {
        _cancel()
        snapshot = null
        busy = false
        failures = 0
        _lastEventId = -1
        if (url) poll()
    }
    onInFrontChanged: if (inFront && url) poll()

    function poll() {
        if (_xhr) return
        var request = ++_request
        var xhr = new XMLHttpRequest()
        _xhr = xhr
        xhr.onreadystatechange = function () {
            if (xhr.readyState !== XMLHttpRequest.DONE || request !== _request) return
            _xhr = null
            giveUp.stop()
            var state = null
            if (xhr.status === 200) {
                try { state = JSON.parse(xhr.responseText) } catch (e) { /* not BurPi */ }
            }
            if (state && state.kettles) _onState(state)
            else _onFailure()
        }
        giveUp.restart()
        xhr.open("GET", url + "api/state")
        xhr.send()
    }

    function _cancel() {
        ++_request // answers to older requests are ignored
        giveUp.stop()
        if (_xhr) {
            var old = _xhr
            _xhr = null
            old.abort()
        }
    }

    function _onState(state) {
        var news = State.newAlerts(state, _lastEventId)
        _lastEventId = news.lastId
        _lastAnswer = Date.now()
        failures = 0
        snapshot = state
        busy = State.busy(state)
        news.alerts.forEach(function (a) { monitor.alert(a.title, a.text) })
        answered()
    }

    function _onFailure() {
        failures++
        // Don't keep the phone awake forever for a BurPi that was switched off.
        if (busy && Date.now() - _lastAnswer > 10 * 60 * 1000) busy = false
    }

    Timer {
        interval: monitor.inFront || monitor.busy ? 5000 : 30000
        running: monitor.url !== ""
        repeat: true
        onTriggered: monitor.poll()
    }

    Timer {
        id: giveUp
        interval: 8000
        onTriggered: {
            monitor._cancel()
            monitor._onFailure()
        }
    }
}
