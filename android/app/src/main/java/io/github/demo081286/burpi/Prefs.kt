package io.github.demo081286.burpi

import android.content.Context

/** The BurPi the app last used. */
object Prefs {
    private const val FILE = "burpi"
    private const val URL = "url"
    private const val NAME = "name"

    fun url(ctx: Context): String? = ctx.getSharedPreferences(FILE, Context.MODE_PRIVATE).getString(URL, null)

    fun name(ctx: Context): String? = ctx.getSharedPreferences(FILE, Context.MODE_PRIVATE).getString(NAME, null)

    fun save(ctx: Context, url: String, name: String?) {
        val p = ctx.getSharedPreferences(FILE, Context.MODE_PRIVATE).edit().putString(URL, url)
        if (name != null) p.putString(NAME, name)
        p.apply()
    }
}
