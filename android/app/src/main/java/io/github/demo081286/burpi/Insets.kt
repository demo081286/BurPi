package io.github.demo081286.burpi

import android.app.Activity
import android.os.Build
import android.view.View
import android.view.WindowInsets

/**
 * Draws behind the status and navigation bars (Android 15 does that for every app) and pads
 * [root] so nothing ends up under them or under the keyboard.
 */
fun Activity.fitSystemBars(root: View) {
    if (Build.VERSION.SDK_INT < 30) return // older versions keep the content between the bars
    window.setDecorFitsSystemWindows(false)
    val base = intArrayOf(root.paddingLeft, root.paddingTop, root.paddingRight, root.paddingBottom)
    root.setOnApplyWindowInsetsListener { v, insets ->
        val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
        v.setPadding(base[0] + bars.left, base[1] + bars.top, base[2] + bars.right, base[3] + bars.bottom)
        WindowInsets.CONSUMED
    }
}
