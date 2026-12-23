.pragma library
.import "alerts.js" as Alerts

// Reads BurPi's GET /api/state (Runtime.snapshot in burpi/).

// The alerts the web UI would show for one event (onEvent in web/app.js), or null.
function alertFor(event, language) {
    var t = Alerts.STRINGS[language] || Alerts.STRINGS.en
    switch (event.type) {
    case "hop_addition": return { title: t.hop_now + ": " + event.name, text: event.amount || "" }
    case "action_required": return { title: t.action_needed + ": " + event.name, text: event.message || "" }
    case "boil_started": return { title: t.ev_boil_started, text: "" }
    case "session_done": return { title: t.session_done_title, text: t.session_done_text }
    case "fault": return { title: t.fault_title, text: t.ev_fault }
    }
    return null
}

// New alerts since event number lastId. lastId < 0 means "just connected": old events are skipped.
function newAlerts(snapshot, lastId) {
    var events = snapshot.events || []
    var maxId = events.length ? events[events.length - 1].id : 0
    var out = []
    if (lastId >= 0) {
        if (maxId < lastId) lastId = 0 // BurPi restarted and counts from the start again
        for (var i = 0; i < events.length; i++) {
            var a = events[i].id > lastId ? alertFor(events[i], snapshot.language) : null
            if (a) out.push(a)
        }
    }
    return { lastId: maxId, alerts: out }
}

function brewing(snapshot) {
    var s = snapshot.session
    return !!s && (s.state === "running" || s.state === "paused")
}

// A brew, manual mode or autotune: BurPi may be heating (tellAppBusy in web/app.js).
function busy(snapshot) {
    return brewing(snapshot) || (snapshot.kettles || []).some(function (k) { return !!k.mode && k.mode !== "off" })
}

function kettle(snapshot) {
    var id = (snapshot.session && snapshot.session.kettle) || "main"
    var kettles = snapshot.kettles || []
    for (var i = 0; i < kettles.length; i++) if (kettles[i].id === id) return kettles[i]
    return kettles[0] || null
}

function degrees(celsius, unit) {
    if (celsius === null || celsius === undefined) return "–"
    var v = unit === "F" ? celsius * 9 / 5 + 32 : celsius
    return v.toFixed(1) + "°"
}

function stepName(snapshot) {
    if (!brewing(snapshot)) return ""
    var step = snapshot.session.steps[snapshot.session.index]
    return step ? step.name || "" : ""
}
