package io.github.demo081286.burpi

import android.content.Context
import android.net.ConnectivityManager
import android.net.LinkProperties
import android.net.NetworkCapabilities
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Handler
import android.os.Looper
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.Inet4Address
import java.net.InetSocketAddress
import java.net.Socket
import java.net.URL
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger

/** A BurPi that answered on the network. */
data class FoundBurPi(val url: String, val name: String, val version: String)

/**
 * Finds BurPis on the local network in two ways at once:
 *
 * 1. mDNS / DNS-SD: BurPi announces `_burpi._tcp` through avahi (deploy/burpi.avahi-service).
 * 2. A quick scan of the phone's own /24 subnet on port 8080, for BurPis installed before the
 *    announcement existed and for networks that drop multicast.
 *
 * Every candidate is checked with GET /api/state before it is reported, on the main thread.
 */
class BurPiFinder(
    context: Context,
    private val onFound: (FoundBurPi) -> Unit,
    private val onScanDone: () -> Unit,
) {
    companion object {
        const val SERVICE_TYPE = "_burpi._tcp"
        private const val SCAN_THREADS = 48
        private const val CONNECT_TIMEOUT_MS = 500
        private const val MIN_SEARCH_MS = 5_000L

        /** Asks [url] whether it is a BurPi. Blocking: call it off the main thread. */
        fun probe(url: String, timeoutMs: Int = 2_500): FoundBurPi? = try {
            val conn = URL(url + "api/state").openConnection() as HttpURLConnection
            conn.connectTimeout = timeoutMs
            conn.readTimeout = timeoutMs
            conn.instanceFollowRedirects = false
            try {
                if (conn.responseCode != 200) null else {
                    val body = conn.inputStream.bufferedReader().use { it.readText() }
                    val json = JSONObject(body)
                    if (!json.has("kettles") || !json.has("version")) null
                    else FoundBurPi(url, json.optString("name").ifBlank { "BurPi" }, json.optString("version"))
                }
            } finally {
                conn.disconnect()
            }
        } catch (e: Exception) {
            null
        }
    }

    private val appContext = context.applicationContext
    private val nsd = appContext.getSystemService(NsdManager::class.java)
    private val connectivity = appContext.getSystemService(ConnectivityManager::class.java)
    private val main = Handler(Looper.getMainLooper())
    private val reported = ConcurrentHashMap.newKeySet<String>()
    private var pool: ExecutorService? = null
    private var discovery: NsdManager.DiscoveryListener? = null
    private val resolveQueue = ArrayDeque<NsdServiceInfo>()
    private var resolving = false
    private var generation = 0

    fun start() {
        stop()
        val gen = ++generation
        reported.clear()
        val workers = Executors.newFixedThreadPool(SCAN_THREADS)
        pool = workers
        startNsd(gen)
        startScan(gen, workers)
    }

    fun stop() {
        generation++
        discovery?.let { runCatching { nsd?.stopServiceDiscovery(it) } }
        discovery = null
        resolveQueue.clear()
        resolving = false
        pool?.shutdownNow()
        pool = null
    }

    private fun check(gen: Int, url: String) {
        val workers = pool ?: return
        if (!reported.add(url)) return
        runCatching {
            workers.execute {
                val found = probe(url)
                if (found != null) main.post { if (gen == generation) onFound(found) }
                else reported.remove(url)
            }
        }
    }

    // ------------------------------------------------------------------ mDNS
    private fun startNsd(gen: Int) {
        val manager = nsd ?: return
        val listener = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(serviceType: String) {}
            override fun onDiscoveryStopped(serviceType: String) {}
            override fun onStartDiscoveryFailed(serviceType: String, errorCode: Int) {}
            override fun onStopDiscoveryFailed(serviceType: String, errorCode: Int) {}
            override fun onServiceLost(service: NsdServiceInfo) {}
            override fun onServiceFound(service: NsdServiceInfo) {
                main.post { if (gen == generation) queueResolve(gen, service) }
            }
        }
        discovery = listener
        runCatching { manager.discoverServices(SERVICE_TYPE, NsdManager.PROTOCOL_DNS_SD, listener) }
    }

    // Older Android versions can only resolve one service at a time.
    private fun queueResolve(gen: Int, service: NsdServiceInfo) {
        resolveQueue.addLast(service)
        resolveNext(gen)
    }

    @Suppress("DEPRECATION") // resolveService and .host still work, and cover API 26-33 too
    private fun resolveNext(gen: Int) {
        if (resolving || gen != generation) return
        val next = resolveQueue.removeFirstOrNull() ?: return
        val manager = nsd ?: return
        resolving = true
        val done = { info: NsdServiceInfo? ->
            main.post {
                if (gen != generation) return@post
                resolving = false
                val host = info?.host?.hostAddress?.substringBefore('%')
                if (info != null && host != null && info.port > 0) {
                    BurPiAddress.forHost(host, info.port)?.let { check(gen, it) }
                }
                resolveNext(gen)
            }
            Unit
        }
        val ok = runCatching {
            manager.resolveService(next, object : NsdManager.ResolveListener {
                override fun onResolveFailed(serviceInfo: NsdServiceInfo, errorCode: Int) { done(null) }
                override fun onServiceResolved(serviceInfo: NsdServiceInfo) { done(serviceInfo) }
            })
        }.isSuccess
        if (!ok) done(null)
    }

    // ------------------------------------------------------------------ subnet scan
    private fun startScan(gen: Int, workers: ExecutorService) {
        val started = System.currentTimeMillis()
        val bases = localSubnets()
        val total = bases.size * 254
        val left = AtomicInteger(total)
        val finish = {
            val wait = (MIN_SEARCH_MS - (System.currentTimeMillis() - started)).coerceAtLeast(0)
            main.postDelayed({ if (gen == generation) onScanDone() }, wait)
        }
        if (total == 0) { finish(); return }
        for (base in bases) {
            for (i in 1..254) {
                val ip = "$base.$i"
                runCatching {
                    workers.execute {
                        try {
                            if (gen == generation && portOpen(ip, BurPiAddress.DEFAULT_PORT)) {
                                BurPiAddress.forHost(ip, BurPiAddress.DEFAULT_PORT)?.let { url ->
                                    main.post { if (gen == generation) check(gen, url) }
                                }
                            }
                        } finally {
                            if (left.decrementAndGet() == 0) finish()
                        }
                    }
                }
            }
        }
    }

    private fun portOpen(ip: String, port: Int): Boolean = try {
        Socket().use { it.connect(InetSocketAddress(ip, port), CONNECT_TIMEOUT_MS); true }
    } catch (e: Exception) {
        false
    }

    /** "192.168.1" for each WiFi or Ethernet network the phone is on with a private IPv4 address. */
    private fun localSubnets(): Set<String> {
        val cm = connectivity ?: return emptySet()
        val out = linkedSetOf<String>()
        @Suppress("DEPRECATION") // allNetworks: the replacement needs a callback; this is a one-off look
        val networks = cm.allNetworks
        for (network in networks) {
            val caps = cm.getNetworkCapabilities(network) ?: continue
            if (!caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) &&
                !caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)) continue
            val props: LinkProperties = cm.getLinkProperties(network) ?: continue
            for (la in props.linkAddresses) {
                val addr = la.address as? Inet4Address ?: continue
                val ip = addr.hostAddress ?: continue
                if (!BurPiAddress.isLocal(ip) || ip.startsWith("127.")) continue
                out.add(ip.substringBeforeLast('.'))
            }
        }
        return out
    }
}
