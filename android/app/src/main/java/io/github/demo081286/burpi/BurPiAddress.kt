package io.github.demo081286.burpi

/**
 * Turns what people type ("192.168.1.50", "burpi.local:8081", "http://10.0.0.5:8080/") into the
 * base URL of a BurPi, and decides which addresses count as "local". BurPi's API only answers on
 * the local network (burpi/access.py), so the app only ever shows local http addresses inside
 * its WebView.
 */
object BurPiAddress {
    const val DEFAULT_PORT = 8080

    /** Base URL like "http://192.168.1.50:8080/", or null when [input] isn't an address. */
    fun normalize(input: String): String? {
        var s = input.trim()
        if (s.isEmpty()) return null
        if (s.startsWith("https://", ignoreCase = true)) return null // BurPi serves plain HTTP
        if (s.startsWith("http://", ignoreCase = true)) s = s.substring(7)
        s = s.substringBefore('/').substringBefore('?').substringBefore('#')
        if (s.isEmpty() || s.contains('@') || s.any { it.isWhitespace() }) return null

        val host: String
        val port: Int
        when {
            s.startsWith("[") -> { // [fe80::1]:8080
                val end = s.indexOf(']')
                if (end < 0) return null
                host = s.substring(0, end + 1)
                val rest = s.substring(end + 1)
                port = when {
                    rest.isEmpty() -> DEFAULT_PORT
                    rest.startsWith(":") -> rest.substring(1).toIntOrNull() ?: return null
                    else -> return null
                }
                if (!isIpv6(host.substring(1, host.length - 1))) return null
            }
            s.count { it == ':' } == 1 -> {
                host = s.substringBefore(':')
                port = s.substringAfter(':').toIntOrNull() ?: return null
            }
            s.contains(':') -> { // bare IPv6
                if (!isIpv6(s)) return null
                host = "[$s]"
                port = DEFAULT_PORT
            }
            else -> {
                host = s
                port = DEFAULT_PORT
            }
        }
        if (host.isEmpty() || port !in 1..65535) return null
        if (!host.startsWith("[")) {
            if (!host.all { it.isLetterOrDigit() || it == '.' || it == '-' }) return null
            if (host.startsWith(".") || host.startsWith("-") || host.contains("..")) return null
        }
        return "http://${host.lowercase()}:$port/"
    }

    /** Base URL for a host and port found on the network (IPv6 gets its brackets). */
    fun forHost(host: String, port: Int): String? =
        normalize(if (host.contains(':')) "[$host]:$port" else "$host:$port")

    /** "http://192.168.1.50:8080/" -> "192.168.1.50:8080", for showing to people. */
    fun display(url: String): String = url.removePrefix("http://").removeSuffix("/")

    /**
     * True for addresses that can only be on the local network: private and link-local IPv4,
     * loopback, IPv6 link-local and unique-local, single-label names and the local DNS suffixes
     * BurPi accepts in its Host check.
     */
    fun isLocal(host: String): Boolean {
        val h = host.lowercase().removePrefix("[").removeSuffix("]").removeSuffix(".")
        if (h.isEmpty()) return false
        ipv4(h)?.let { (a, b) ->
            return a == 10 || a == 127 || (a == 172 && b in 16..31) || (a == 192 && b == 168) ||
                (a == 169 && b == 254)
        }
        if (h.contains(':')) {
            if (!isIpv6(h)) return false
            return h == "::1" || h.startsWith("fe8") || h.startsWith("fe9") || h.startsWith("fea") ||
                h.startsWith("feb") || h.startsWith("fc") || h.startsWith("fd")
        }
        if (h.all { it.isDigit() || it == '.' }) return false // a broken IPv4 address
        if (!h.contains('.')) return true // "burpi", "raspberrypi"
        return LOCAL_SUFFIXES.any { h.endsWith(it) }
    }

    private val LOCAL_SUFFIXES = listOf(".local", ".lan", ".home.arpa", ".localdomain")

    /** First two octets of a dotted IPv4 address, or null. */
    private fun ipv4(h: String): Pair<Int, Int>? {
        val parts = h.split('.')
        if (parts.size != 4) return null
        val n = parts.map { p -> p.toIntOrNull()?.takeIf { it in 0..255 && p.length in 1..3 } ?: return null }
        return n[0] to n[1]
    }

    private fun isIpv6(h: String): Boolean =
        h.count { it == ':' } >= 2 && h.all { it.isDigit() || it in 'a'..'f' || it in 'A'..'F' || it == ':' || it == '.' }
}
