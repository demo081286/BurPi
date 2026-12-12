package io.github.demo081286.burpi

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import java.util.concurrent.atomic.AtomicInteger

object Notifications {
    const val CHANNEL_ALERTS = "alerts"
    const val CHANNEL_BREWING = "brewing"
    const val ID_BREWING = 1
    private val nextAlertId = AtomicInteger(100)

    fun createChannels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_ALERTS, ctx.getString(R.string.channel_alerts), NotificationManager.IMPORTANCE_HIGH).apply {
                description = ctx.getString(R.string.channel_alerts_desc)
                enableVibration(true)
                vibrationPattern = longArrayOf(0, 400, 200, 400, 200, 400)
            },
        )
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_BREWING, ctx.getString(R.string.channel_brewing), NotificationManager.IMPORTANCE_LOW).apply {
                description = ctx.getString(R.string.channel_brewing_desc)
                setShowBadge(false)
            },
        )
    }

    fun allowed(ctx: Context): Boolean =
        Build.VERSION.SDK_INT < 33 ||
            ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    /** Opens the running BrewActivity (or a new one) when a notification is tapped. */
    fun openApp(ctx: Context): PendingIntent {
        val intent = Intent(ctx, BrewActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        return PendingIntent.getActivity(ctx, 0, intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    }

    /** A brew alert from the web UI (hop addition, step that needs you, fault ...). */
    fun alert(ctx: Context, title: String, text: String) {
        if (!allowed(ctx)) return
        createChannels(ctx)
        val n = Notification.Builder(ctx, CHANNEL_ALERTS)
            .setSmallIcon(R.drawable.ic_notification)
            .setColor(ctx.getColor(R.color.amber))
            .setContentTitle(title.ifBlank { ctx.getString(R.string.app_name) })
            .setContentText(text)
            .setStyle(Notification.BigTextStyle().bigText(text))
            .setCategory(Notification.CATEGORY_ALARM)
            .setAutoCancel(true)
            .setContentIntent(openApp(ctx))
            .build()
        ctx.getSystemService(NotificationManager::class.java)?.notify(nextAlertId.incrementAndGet(), n)
    }

    fun brewing(ctx: Context): Notification {
        createChannels(ctx)
        return Notification.Builder(ctx, CHANNEL_BREWING)
            .setSmallIcon(R.drawable.ic_notification)
            .setColor(ctx.getColor(R.color.amber))
            .setContentTitle(ctx.getString(R.string.brewing_title))
            .setContentText(ctx.getString(R.string.brewing_text))
            .setOngoing(true)
            .setContentIntent(openApp(ctx))
            .build()
    }
}
