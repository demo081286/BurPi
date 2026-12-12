package io.github.demo081286.burpi

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import java.util.concurrent.Executors

/**
 * The start screen: opens the last BurPi straight away when it answers, and otherwise lists the
 * BurPis found on the network, with a field to type an address by hand.
 */
class ConnectActivity : Activity() {
    companion object {
        /** Set by BrewActivity's "Choose another BurPi": show the list, don't reconnect. */
        const val EXTRA_CHOOSE = "choose"
    }

    private lateinit var status: TextView
    private lateinit var progress: ProgressBar
    private lateinit var foundList: LinearLayout
    private lateinit var address: EditText
    private lateinit var addressError: TextView
    private lateinit var connectButton: Button
    private val background = Executors.newSingleThreadExecutor()
    private val found = linkedMapOf<String, FoundBurPi>()
    private var finder: BurPiFinder? = null
    private var searching = false
    private var busy = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_connect)
        fitSystemBars(findViewById(R.id.root))
        Notifications.createChannels(this)
        status = findViewById(R.id.status)
        progress = findViewById(R.id.progress)
        foundList = findViewById(R.id.found)
        address = findViewById(R.id.address)
        addressError = findViewById(R.id.address_error)
        connectButton = findViewById(R.id.connect)
        finder = BurPiFinder(this, ::onFound, ::onSearchDone)

        findViewById<Button>(R.id.search_again).setOnClickListener { search() }
        connectButton.setOnClickListener { connectManually() }
        address.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == EditorInfo.IME_ACTION_GO) { connectManually(); true } else false
        }

        val last = Prefs.url(this)
        if (last != null) address.setText(BurPiAddress.display(last))
        val choose = intent.getBooleanExtra(EXTRA_CHOOSE, false)
        if (last != null && !choose && savedInstanceState == null) reconnect(last) else search()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
    }

    override fun onRestart() {
        super.onRestart()
        // Back from the BurPi screen: look again, things may have changed.
        if (!busy) search()
    }

    override fun onStop() {
        super.onStop()
        finder?.stop()
        searching = false
    }

    override fun onDestroy() {
        finder?.stop()
        background.shutdownNow()
        super.onDestroy()
    }

    /** Try the BurPi used last time; fall back to searching if it doesn't answer. */
    private fun reconnect(url: String) {
        busy = true
        progress.visibility = View.VISIBLE
        status.text = getString(R.string.connecting, Prefs.name(this) ?: BurPiAddress.display(url))
        background.execute {
            val burpi = BurPiFinder.probe(url)
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                busy = false
                if (burpi != null) open(burpi) else search()
            }
        }
    }

    private fun search() {
        found.clear()
        foundList.removeAllViews()
        searching = true
        progress.visibility = View.VISIBLE
        status.text = getString(R.string.searching)
        finder?.start()
    }

    private fun onFound(burpi: FoundBurPi) {
        if (found.containsKey(burpi.url)) return
        found[burpi.url] = burpi
        if (!searching) status.text = getString(R.string.found_some)
        val last = Prefs.url(this)
        val label = buildString {
            append(burpi.name)
            append("\n")
            append(BurPiAddress.display(burpi.url))
            if (burpi.version.isNotBlank()) append("  ·  v").append(burpi.version)
            if (burpi.url == last) append("  ·  ").append(getString(R.string.last_used))
        }
        val button = Button(this, null, 0, R.style.BurPi_Button).apply {
            text = label
            textAlignment = View.TEXT_ALIGNMENT_VIEW_START
            setPadding(paddingLeft, 16.dp, paddingRight, 16.dp)
            setOnClickListener { open(burpi) }
        }
        val lp = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT)
        lp.bottomMargin = 8.dp
        foundList.addView(button, lp)
    }

    private fun onSearchDone() {
        searching = false
        progress.visibility = View.GONE
        status.text = getString(if (found.isEmpty()) R.string.found_none else R.string.found_some)
    }

    private fun connectManually() {
        addressError.visibility = View.GONE
        val url = BurPiAddress.normalize(address.text.toString())
        if (url == null) {
            addressError.text = getString(R.string.bad_address)
            addressError.visibility = View.VISIBLE
            return
        }
        getSystemService(InputMethodManager::class.java)?.hideSoftInputFromWindow(address.windowToken, 0)
        connectButton.isEnabled = false
        background.execute {
            val burpi = BurPiFinder.probe(url, 4_000)
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                connectButton.isEnabled = true
                if (burpi != null) open(burpi) else {
                    addressError.text = getString(R.string.no_answer, BurPiAddress.display(url))
                    addressError.visibility = View.VISIBLE
                }
            }
        }
    }

    private fun open(burpi: FoundBurPi) {
        finder?.stop()
        searching = false
        Prefs.save(this, burpi.url, burpi.name)
        startActivity(Intent(this, BrewActivity::class.java))
    }

    private val Int.dp: Int get() = (this * resources.displayMetrics.density).toInt()
}
