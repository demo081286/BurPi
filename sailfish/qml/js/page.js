.pragma library

// Runs inside BurPi's web page. Links that open a new tab (Brewfather, GitHub, Ko-fi) belong in
// the phone's browser, and brew log downloads are saved by the app. The page's title is the one
// channel out of the page that works the same in every version of Sailfish's browser engine, so
// the address goes there for a moment.
var OPEN_PREFIX = "burpi-open:"
var DOWNLOAD_PREFIX = "burpi-download:"

var SCRIPT = "(function () {"
    + "if (window.burpiSailfish) return; window.burpiSailfish = true;"
    + "var title = document.title;"
    + "document.addEventListener('click', function (e) {"
    + "  var a = e.target.closest ? e.target.closest('a[target=_blank], a[download]') : null;"
    + "  if (!a || !/^https?:/.test(a.href)) return;"
    + "  e.preventDefault();"
    + "  document.title = (a.hasAttribute('download') ? '" + DOWNLOAD_PREFIX + "' : '" + OPEN_PREFIX + "') + a.href;"
    + "  setTimeout(function () { document.title = title; }, 500);"
    + "}, true);"
    + "})();"

function _after(prefix, title) {
    var s = String(title)
    if (s.indexOf(prefix) !== 0) return ""
    var url = s.slice(prefix.length)
    return /^https?:\/\//.test(url) ? url : ""
}

// The link or download in a page title set by SCRIPT, or "".
function linkIn(title) { return _after(OPEN_PREFIX, title) }
function downloadIn(title) { return _after(DOWNLOAD_PREFIX, title) }
