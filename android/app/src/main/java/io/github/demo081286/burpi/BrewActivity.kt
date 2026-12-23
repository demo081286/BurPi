package io.github.demo081286.burpi

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.DownloadManager
import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.VibrationEffect
import android.os.Vibrator
import android.view.View
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.TextView
import android.widget.Toast

/**
 * Shows BurPi's own web UI, served by the Pi, so the app always has the same features and
 * languages as the BurPi it talks to. Adds what a browser tab can't do: notifications for brew
 * alerts, keeping the screen and connection on while BurPi heats, and a way back to the list.
 */
class BrewActivity : Activity() {
    companion object {
        private const val REQUEST_FILE = 1
        private const val REQUEST_NOTIFICATIONS = 2
    }

    private lateinit var web: WebView
    private lateinit var loading: View
    private lateinit var error: View
    private lateinit var errorText: TextView
    private lateinit var base: Uri
    private var fileCallback: ValueCallback<Array<Uri>>? = null
    private var visible = false
    private var brewing = false
    private var failed = false

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val url = Prefs.url(this)
        if (url == null) {
            chooseOther()
            return
        }
        base = Uri.parse(url)
        setContentView(R.layout.activity_brew)
        fitSystemBars(findViewById(R.id.root))
        web = findViewById(R.id.web)
        loading = findViewById(R.id.loading)
        error = findViewById(R.id.error)
        errorText = findViewById(R.id.error_text)
        findViewById<Button>(R.id.retry).setOnClickListener { load() }
        findViewById<Button>(R.id.choose_other).setOnClickListener { chooseOther() }

        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true // language, unit and keyboard choices live in localStorage
            mediaPlaybackRequiresUserGesture = false // the alert chime
            allowFileAccess = false
            allowContentAccess = false
            setSupportMultipleWindows(false)
        }
        web.addJavascriptInterface(Bridge(), "BurPiApp")
        web.webViewClient = Client()
        web.webChromeClient = Chrome()
        web.setDownloadListener { url, _, contentDisposition, mimeType, _ ->
            download(url, contentDisposition, mimeType)
        }

        if (savedInstanceState == null || web.restoreState(savedInstanceState) == null) load()
        askForNotifications()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        if (::web.isInitialized) web.saveState(outState)
    }

    override fun onStart() {
        super.onStart()
        visible = true
        if (!::web.isInitialized) return
        web.onResume()
        if (brewing) BrewService.start(this)
    }

    override fun onStop() {
        visible = false
        // While BurPi heats, keep the page running so alerts still arrive (BrewService keeps the
        // process awake). Otherwise let the WebView rest.
        if (::web.isInitialized && !brewing) web.onPause()
        super.onStop()
    }

    override fun onDestroy() {
        BrewService.stop(this)
        if (::web.isInitialized) {
            web.removeJavascriptInterface("BurPiApp")
            web.destroy()
        }
        super.onDestroy()
    }

    @Deprecated("Still called for apps that don't opt in to predictive back")
    override fun onBackPressed() {
        if (::web.isInitialized && !failed && web.canGoBack()) web.goBack()
        else @Suppress("DEPRECATION") super.onBackPressed()
    }

    private fun load() {
        failed = false
        error.visibility = View.GONE
        loading.visibility = View.VISIBLE
        web.loadUrl(base.toString())
    }

    private fun chooseOther() {
        startActivity(
            Intent(this, ConnectActivity::class.java)
                .putExtra(ConnectActivity.EXTRA_CHOOSE, true)
                .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP),
        )
        finish()
    }

    private fun askForNotifications() {
        if (Build.VERSION.SDK_INT >= 33 && !Notifications.allowed(this)) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQUEST_NOTIFICATIONS)
        }
    }

    private fun setBrewing(on: Boolean) {
        if (on == brewing) return
        brewing = on
        if (on) {
            window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            if (visible) BrewService.start(this)
        } else {
            window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            BrewService.stop(this)
            if (!visible) web.onPause()
        }
    }

    private fun alert(title: String, text: String) {
        if (visible) {
            // The page shows the alert and plays its chime; add a buzz for a phone in a pocket.
            val vibrator = getSystemService(Vibrator::class.java)
            runCatching { vibrator?.vibrate(VibrationEffect.createWaveform(longArrayOf(0, 300, 150, 300), -1)) }
        } else {
            Notifications.alert(this, title, text)
        }
    }

    /**
     * Brew log downloads (ZIP, CSV, JSON) from the Brew log screen: saved to the phone's
     * Downloads folder by Android's download manager, which also shows a notification.
     */
    private fun download(url: String, contentDisposition: String?, mimeType: String?) {
        val uri = Uri.parse(url)
        if (!isBurPi(uri)) return
        val name = URLUtil.guessFileName(url, contentDisposition, mimeType)
        val request = DownloadManager.Request(uri)
            .setTitle(name)
            .setMimeType(mimeType)
            .addRequestHeader("X-BurPi", "1")
            .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
        // Android 10+ lets apps save to Downloads without a storage permission. Older phones keep
        // the file in the download manager's own folder; it still opens from the notification.
        if (Build.VERSION.SDK_INT >= 29) {
            request.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name)
        }
        try {
            getSystemService(DownloadManager::class.java).enqueue(request)
            Toast.makeText(this, getString(R.string.downloading, name), Toast.LENGTH_SHORT).show()
        } catch (e: Exception) {
            Toast.makeText(this, getString(R.string.download_failed), Toast.LENGTH_LONG).show()
        }
    }

    /** Same BurPi as [base]: same host and port. */
    private fun isBurPi(uri: Uri): Boolean =
        uri.scheme == "http" && uri.host.equals(base.host, ignoreCase = true) && port(uri) == port(base)

    private fun port(uri: Uri): Int = if (uri.port > 0) uri.port else 80

    /** Called from the web UI (web/app.js, "nativeApp"). Runs on a WebView thread. */
    private inner class Bridge {
        @JavascriptInterface
        fun alert(title: String?, text: String?) {
            runOnUiThread { if (!isDestroyed) this@BrewActivity.alert(title.orEmpty(), text.orEmpty()) }
        }

        /** "github" or "play": the web UI hides links to payments in the Play build. */
        @JavascriptInterface
        fun store(): String = BuildConfig.STORE

        @JavascriptInterface
        fun setBrewing(on: Boolean) {
            runOnUiThread { if (!isDestroyed) this@BrewActivity.setBrewing(on) }
        }
    }

    private inner class Client : WebViewClient() {
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            val uri = request.url
            if (isBurPi(uri)) return false
            // Settings › Network can move BurPi to a new IP address; the page then follows it.
            val host = uri.host
            if (uri.scheme == "http" && host != null && BurPiAddress.isLocal(host) && port(uri) == port(base)) {
                BurPiAddress.forHost(host, port(uri))?.let { url ->
                    Prefs.save(this@BrewActivity, url, null)
                    base = Uri.parse(url)
                }
                return false
            }
            // Anything else (Brewfather, GitHub, help pages) opens in the browser.
            try {
                startActivity(Intent(Intent.ACTION_VIEW, uri))
            } catch (e: ActivityNotFoundException) {
                // nothing to open it with
            }
            return true
        }

        override fun onPageStarted(view: WebView, url: String?, favicon: Bitmap?) {
            failed = false
        }

        override fun onPageFinished(view: WebView, url: String?) {
            loading.visibility = View.GONE
            if (!failed) error.visibility = View.GONE
        }

        override fun onReceivedError(view: WebView, request: WebResourceRequest, err: WebResourceError) {
            if (!request.isForMainFrame) return
            failed = true
            loading.visibility = View.GONE
            errorText.text = getString(R.string.error_text, base.host + ":" + port(base))
            error.visibility = View.VISIBLE
        }
    }

    private inner class Chrome : WebChromeClient() {
        // "Import BeerXML" in Recipes.
        override fun onShowFileChooser(
            view: WebView,
            callback: ValueCallback<Array<Uri>>,
            params: FileChooserParams,
        ): Boolean {
            fileCallback?.onReceiveValue(null)
            fileCallback = callback
            // Any file: BeerXML exports have no reliable MIME type, and BurPi checks the content.
            val pick = Intent(Intent.ACTION_GET_CONTENT)
                .addCategory(Intent.CATEGORY_OPENABLE)
                .setType("*/*")
            return try {
                @Suppress("DEPRECATION")
                startActivityForResult(pick, REQUEST_FILE)
                true
            } catch (e: ActivityNotFoundException) {
                fileCallback = null
                false
            }
        }
    }

    @Deprecated("Activity result API needs androidx; this is the platform way")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode == REQUEST_FILE) {
            fileCallback?.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(resultCode, data))
            fileCallback = null
            return
        }
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
    }
}
