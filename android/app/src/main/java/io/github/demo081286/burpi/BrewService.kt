package io.github.demo081286.burpi

import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.wifi.WifiManager
import android.os.Build
import android.os.IBinder
import android.os.PowerManager

/**
 * Runs while BurPi is heating (a brew, manual mode or autotune) and the app is open. It keeps the
 * app's process, the CPU and WiFi awake, so the web UI's live connection stays open in the
 * background and brew alerts still turn into notifications. It stops as soon as BurPi is idle
 * or the app is closed.
 */
class BrewService : Service() {
    private var wakeLock: PowerManager.WakeLock? = null
    private var wifiLock: WifiManager.WifiLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val n = Notifications.brewing(this)
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(Notifications.ID_BREWING, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        } else {
            startForeground(Notifications.ID_BREWING, n)
        }
        if (wakeLock == null) {
            wakeLock = getSystemService(PowerManager::class.java)
                ?.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "BurPi:brewing")
                ?.apply { setReferenceCounted(false); acquire(12 * 60 * 60 * 1000L) }
        }
        if (wifiLock == null) {
            @Suppress("DEPRECATION") // the low-latency mode only works with the screen on
            wifiLock = applicationContext.getSystemService(WifiManager::class.java)
                ?.createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "BurPi:brewing")
                ?.apply { setReferenceCounted(false); acquire() }
        }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        wakeLock?.let { if (it.isHeld) it.release() }
        wifiLock?.let { if (it.isHeld) it.release() }
        wakeLock = null
        wifiLock = null
        super.onDestroy()
    }

    companion object {
        fun start(ctx: Context) {
            // Only allowed while the app is in the foreground; BrewActivity calls this then.
            runCatching { ctx.startForegroundService(Intent(ctx, BrewService::class.java)) }
        }

        fun stop(ctx: Context) {
            ctx.stopService(Intent(ctx, BrewService::class.java))
        }
    }
}
