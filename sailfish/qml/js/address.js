.pragma library

// Turns what people type ("192.168.1.50", "burpi.local:8081", "http://10.0.0.5:8080/") into the
// base URL of a BurPi, and decides which addresses count as "local". BurPi's API only answers on
// the local network (burpi/access.py), so the app only ever shows local http addresses.
// The same rules as BurPiAddress.kt in the Android app; tests/test_sailfish.py checks them.

var DEFAULT_PORT = 8080
var LOCAL_SUFFIXES = [".local", ".lan", ".home.arpa", ".localdomain"]

function isIpv6(h) {
    return /^[0-9a-f:.]+$/i.test(h) && h.split(":").length > 2
}

function parsePort(text) {
    if (!/^[0-9]{1,5}$/.test(text)) return 0
    var port = parseInt(text, 10)
    return port <= 65535 ? port : 0
}

// Splits "host", "host:port" or "[v6]:port"; null when it isn't an address.
function split(s) {
    var m = /^\[([^\]]+)\](?::(.*))?$/.exec(s)
    if (m) {
        if (!isIpv6(m[1])) return null
        return { host: "[" + m[1].toLowerCase() + "]", port: m[2] === undefined ? DEFAULT_PORT : parsePort(m[2]) }
    }
    if (isIpv6(s)) return { host: "[" + s.toLowerCase() + "]", port: DEFAULT_PORT }
    var parts = s.split(":")
    if (parts.length > 2) return null
    var host = parts[0].toLowerCase()
    if (!/^[a-z0-9][a-z0-9.-]*$/.test(host) || host.indexOf("..") >= 0) return null
    return { host: host, port: parts.length === 2 ? parsePort(parts[1]) : DEFAULT_PORT }
}

// Base URL like "http://192.168.1.50:8080/", or "" when input isn't an address.
function normalize(input) {
    var s = String(input).trim()
    if (/^https:/i.test(s)) return "" // BurPi serves plain HTTP
    s = s.replace(/^http:\/\//i, "").replace(/[\/?#].*$/, "")
    var a = split(s)
    return a && a.port > 0 ? "http://" + a.host + ":" + a.port + "/" : ""
}

// "http://192.168.1.50:8080/" -> "192.168.1.50:8080", for showing to people.
function display(url) {
    return String(url).replace(/^http:\/\//, "").replace(/\/$/, "")
}

// { scheme, base } of a page's address. base is "" for anything but http.
function parse(url) {
    var m = /^([a-z][a-z0-9+.-]*):(?:\/\/([^\/?#]*))?/i.exec(String(url))
    if (!m) return { scheme: "", base: "", host: "", port: 0 }
    var out = { scheme: m[1].toLowerCase(), base: "", host: "", port: 0 }
    if (out.scheme !== "http" || !m[2] || m[2].indexOf("@") >= 0) return out
    // Without a port, a web address means 80, not BurPi's 8080.
    var a = split(/:[0-9]+$/.test(m[2]) && !/^[^\[].*:.*:/.test(m[2]) ? m[2] : m[2] + ":80")
    if (!a || !a.port) return out
    out.host = a.host
    out.port = a.port
    out.base = "http://" + a.host + ":" + a.port + "/"
    return out
}

// True for addresses that can only be on the local network.
function isLocal(host) {
    var h = String(host).toLowerCase().replace(/^\[|\]$/g, "").replace(/\.$/, "")
    if (!h) return false
    if (h.indexOf(":") >= 0) return isIpv6(h) && (h === "::1" || /^(fe[89ab]|f[cd])/.test(h))
    if (/^[0-9.]+$/.test(h)) {
        var n = h.split(".")
        if (n.length !== 4) return false
        for (var i = 0; i < 4; i++) if (!/^[0-9]{1,3}$/.test(n[i]) || Number(n[i]) > 255) return false
        var a = Number(n[0]), b = Number(n[1])
        return a === 10 || a === 127 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168)
            || (a === 169 && b === 254)
    }
    if (h.indexOf(".") < 0) return true // "burpi", "raspberrypi"
    return LOCAL_SUFFIXES.some(function (s) { return h.slice(-s.length) === s })
}

// What to do when the page moves to another address:
//   "stay"     it is still this BurPi
//   "follow"   Settings > Network gave BurPi a new IP address; remember it
//   "external" another site, for the browser
//   "ignore"   about:blank and the like
function navigation(base, url) {
    var p = parse(url)
    if (p.base === base) return "stay"
    if (p.scheme !== "http" && p.scheme !== "https") return "ignore"
    if (p.base && isLocal(p.host) && p.port === parse(base).port) return "follow"
    return "external"
}
