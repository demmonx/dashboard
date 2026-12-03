package dashboard.android

import android.annotation.SuppressLint
import android.content.Intent
import android.content.SharedPreferences
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import android.view.Gravity
import android.view.Menu
import android.view.MenuItem
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.webkit.CookieManager
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat

/**
 * The app's only screen. It shows the web interface that the PC's API serves, in a WebView.
 *
 * The session with the PC is the one the web interface already uses: the first visit shows the
 * pairing screen of the page, and the session cookie it receives stays in the WebView's cookie
 * store (see [CookieManager]), so the app is paired once like a browser is.
 *
 * The other screens are built in code, with the colours of the web interface: the address form
 * (IP and port only), and an explicit message when the PC cannot be reached.
 */
class MainActivity : AppCompatActivity() {

    private lateinit var prefs: SharedPreferences
    private var webView: WebView? = null
    // Incremented at each connection attempt, so that an answer to an older attempt is ignored.
    private var attempt = 0
    private val ui = Handler(Looper.getMainLooper())
    private var dotsTick: Runnable? = null
    // Incremented whenever a network scan is abandoned, read by the scan thread to stop early.
    @Volatile private var scanAttempt = 0
    private var clockTick: Runnable? = null

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // The dashboard is a display left on: keep the screen awake while the app is in front.
        // The flag only applies to this window, so it stops as soon as the app leaves the front.
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE)
        val host = prefs.getString(KEY_HOST, null)
        if (host == null) {
            openAddressForm()
        } else {
            showPage(ServerAddress.url(host, savedPort()))
        }
    }

    override fun onCreateOptionsMenu(menu: Menu): Boolean {
        menu.add(Menu.NONE, MENU_CHANGE, Menu.NONE, R.string.change_address)
        return true
    }

    override fun onOptionsItemSelected(item: MenuItem): Boolean {
        if (item.itemId == MENU_CHANGE) {
            openAddressForm()
            return true
        }
        return super.onOptionsItemSelected(item)
    }

    // Back goes to the previous page of the interface first, and leaves the app only from its
    // first page.
    @Deprecated("Kept for the API 26 WebView back handling; there is no newer hook for it here.")
    override fun onBackPressed() {
        val page = webView
        if (page != null && page.canGoBack()) page.goBack() else super.onBackPressed()
    }

    /** The saved port, or the default one when none was saved. */
    private fun savedPort(): Int = prefs.getInt(KEY_PORT, ServerAddress.DEFAULT_PORT)

    /** Opens the address form, filled in with the saved address and the given port. */
    private fun openAddressForm(port: Int = savedPort()) {
        showAddressForm(prefs.getString(KEY_HOST, "").orEmpty(), port)
    }

    /** Shows the address form: the IP address and the port of the PC, or a network scan. */
    private fun showAddressForm(host: String, port: Int) {
        leaveScreen()
        // A text keyboard with the URI layout: it shows the dot and the letters of a host name,
        // which the decimal keypad does not offer on every keyboard.
        val hostField = field(getString(R.string.hint_ip), InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI)
            .apply { setText(host) }
        val portField = field(getString(R.string.hint_port), InputType.TYPE_CLASS_NUMBER)
            .apply { setText(port.toString()) }
        val error = TextView(this).apply {
            setTextColor(color(R.color.error))
            textSize = 14f
            visibility = View.GONE
        }
        val connect = button(getString(R.string.connect), primary = true) {
            val typedHost = hostField.text.toString().trim()
            val typedPort = ServerAddress.parsePort(portField.text.toString())
            when {
                !ServerAddress.isValidHost(typedHost) -> showError(error, R.string.ip_invalid)
                typedPort == null -> showError(error, R.string.port_invalid)
                else -> {
                    prefs.edit().putString(KEY_HOST, typedHost).putInt(KEY_PORT, typedPort).apply()
                    showPage(ServerAddress.url(typedHost, typedPort))
                }
            }
        }
        val scan = button(getString(R.string.scan_network), primary = false) {
            showScan(ServerAddress.parsePort(portField.text.toString()) ?: ServerAddress.DEFAULT_PORT)
        }
        setContentView(screen(
            appName(),
            title(getString(R.string.address_title)),
            body(getString(R.string.address_help)),
            hostField,
            portField,
            error,
            connect,
            scan,
            header = true,
        ))
    }

    /**
     * Looks for the dashboard on the local /24 network, on [port]. Each PC that answers is added
     * to a list as a button; tapping one connects to it. The search stops when the screen changes.
     */
    private fun showScan(port: Int) {
        leaveScreen()
        val token = scanAttempt
        val localIp = LanScan.localIpv4()
        val manual = button(getString(R.string.enter_manually), primary = false) { openAddressForm(port) }
        if (localIp == null) {
            setContentView(screen(title(getString(R.string.scan_title)), body(getString(R.string.scan_no_network)), manual))
            return
        }
        val subnet = localIp.substringBeforeLast('.') + ".0/24"
        val status = body(getString(R.string.scan_running, subnet, port))
        val results = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val again = button(getString(R.string.scan_again), primary = true) { showScan(port) }
        again.visibility = View.GONE
        setContentView(screen(title(getString(R.string.scan_title)), status, results, manual, again))

        Thread {
            val count = LanScan.scan(
                hosts = LanScan.hostsOf(localIp),
                port = port,
                shouldStop = { token != scanAttempt },
                onFound = { found ->
                    runOnUiThread {
                        if (token != scanAttempt) return@runOnUiThread
                        results.addView(hostButton(found, port), LinearLayout.LayoutParams(
                            ViewGroup.LayoutParams.MATCH_PARENT,
                            ViewGroup.LayoutParams.WRAP_CONTENT,
                        ).apply { topMargin = dp(8) })
                    }
                },
            )
            runOnUiThread {
                if (token != scanAttempt) return@runOnUiThread
                status.text = if (count == 0) getString(R.string.scan_none, port) else getString(R.string.scan_done, count)
                again.visibility = View.VISIBLE
            }
        }.start()
    }

    /** A button for a PC found by the scan: it saves that PC and connects to it. */
    private fun hostButton(found: LanScan.Host, port: Int): Button =
        button("${found.hostname}  (${found.address})", primary = false) {
            prefs.edit().putString(KEY_HOST, found.address).putInt(KEY_PORT, port).apply()
            showPage(ServerAddress.url(found.address, port))
        }

    /**
     * Connects to the PC at [address]: first a short check of its health address, shown on the
     * "Connecting" screen for at most [CONNECT_TIMEOUT_MS]. Only when it answers is the interface
     * loaded in the WebView; otherwise the explicit unreachable message is shown.
     */
    private fun showPage(address: String) {
        val attemptId = ++attempt
        showConnecting(address)
        Thread {
            val reachable = Reachability.answers(ServerAddress.healthUrl(address), CONNECT_TIMEOUT_MS)
            runOnUiThread {
                // A later attempt (or a screen change) makes this answer stale: ignore it.
                if (attemptId != attempt) return@runOnUiThread
                if (reachable) loadPage(address) else showUnreachable(address)
            }
        }.start()
    }

    /** The "Connecting" screen: the address, and three dots that blink in turn. */
    private fun showConnecting(address: String) {
        leaveScreen()
        val dots = List(3) {
            TextView(this).apply {
                text = "●"
                textSize = 28f
                setTextColor(color(R.color.accent))
            }
        }
        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            dots.forEach { addView(it, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginStart = dp(6); marginEnd = dp(6) }) }
        }
        setContentView(screen(
            title(getString(R.string.connecting_title)),
            body(getString(R.string.connecting_text, address)),
            row,
        ))
        startDots(dots)
    }

    /** Makes the dots blink in turn: one is solid, the others faded, every [DOT_PERIOD_MS]. */
    private fun startDots(dots: List<TextView>) {
        stopDots()
        var step = 0
        val tick = object : Runnable {
            override fun run() {
                dots.forEachIndexed { index, dot -> dot.alpha = if (index == step) 1f else 0.2f }
                step = (step + 1) % dots.size
                ui.postDelayed(this, DOT_PERIOD_MS)
            }
        }
        dotsTick = tick
        ui.post(tick)
    }

    /** Stops the blinking, when another screen replaces the connecting one. */
    private fun stopDots() {
        dotsTick?.let { ui.removeCallbacks(it) }
        dotsTick = null
    }

    /**
     * Called before any screen replaces the current one: stops the blinking, abandons a running
     * network scan (its late answers are then ignored) and forgets the WebView.
     */
    private fun leaveScreen() {
        stopDots()
        stopClock()
        scanAttempt++
        webView = null
    }

    /** Loads the interface of the PC at [address] in a WebView that keeps its cookies. */
    @SuppressLint("SetJavaScriptEnabled")
    private fun loadPage(address: String) {
        leaveScreen()
        val page = WebView(this)
        CookieManager.getInstance().setAcceptCookie(true)
        page.setBackgroundColor(color(R.color.bg))
        page.settings.javaScriptEnabled = true
        page.settings.domStorageEnabled = true
        page.webViewClient = object : WebViewClient() {
            // Links to other sites open in the browser; the interface itself stays here.
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                if (ServerAddress.isSameService(address, request.url.toString())) return false
                startActivity(Intent(Intent.ACTION_VIEW, request.url))
                return true
            }

            // No answer from the PC (service stopped, other network, wrong address): say so
            // explicitly instead of showing a blank page.
            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (request.isForMainFrame) showUnreachable(address)
            }

            // The PC answers but has no interface at that address (the web build is missing).
            override fun onReceivedHttpError(
                view: WebView,
                request: WebResourceRequest,
                response: WebResourceResponse,
            ) {
                if (request.isForMainFrame && response.statusCode == 404) showNoInterface(address)
            }
        }
        webView = page
        setContentView(page)
        page.loadUrl("$address/")
    }

    /** The PC did not answer at all: the address, and a checklist of what to verify. */
    private fun showUnreachable(address: String) {
        leaveScreen()
        setContentView(screen(
            title(getString(R.string.unreachable_title)),
            body(getString(R.string.unreachable_text, address)),
            body(getString(R.string.unreachable_checklist)),
            button(getString(R.string.retry), primary = true) { showPage(address) },
            button(getString(R.string.change_address), primary = false) { openAddressForm() },
        ))
    }

    /** The PC answered, but the interface files are not there. */
    private fun showNoInterface(address: String) {
        leaveScreen()
        setContentView(screen(
            title(getString(R.string.no_interface_title)),
            body(getString(R.string.no_interface_text, address)),
            button(getString(R.string.retry), primary = true) { showPage(address) },
            button(getString(R.string.change_address), primary = false) { openAddressForm() },
        ))
    }

    // ----- Building the screens, with the colours of the web interface -----

    /**
     * A page: the background, and one rounded card centred on it with the given views. With
     * [header], the clock and the pairing status are shown across the top, as in the web interface.
     */
    private fun screen(vararg views: View, header: Boolean = false): LinearLayout {
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = rounded(color(R.color.card), color(R.color.line))
            setPadding(dp(24), dp(24), dp(24), dp(24))
            stack(*views)
        }
        val cardWidth = minOf(resources.displayMetrics.widthPixels - dp(48), dp(480))
        // The middle row takes the space left under the header, so the card stays centred.
        val centre = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            addView(card, LinearLayout.LayoutParams(cardWidth, ViewGroup.LayoutParams.WRAP_CONTENT))
        }
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(color(R.color.bg))
            setPadding(dp(24), dp(24), dp(24), dp(24))
            if (header) addView(statusRow(), LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
            addView(centre, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        }
    }

    /** The top row: the clock in the middle, and the "Pairing needed" pill on the right. */
    private fun statusRow(): LinearLayout {
        val time = TextView(this).apply {
            textSize = 36f
            gravity = Gravity.CENTER
            setTextColor(color(R.color.text))
        }
        val date = TextView(this).apply {
            textSize = 14f
            gravity = Gravity.CENTER
            setTextColor(color(R.color.muted))
        }
        val pill = TextView(this).apply {
            text = getString(R.string.pairing_needed)
            textSize = 14f
            setTextColor(color(R.color.muted))
            background = rounded(color(R.color.card), color(R.color.line)).apply { cornerRadius = dp(20).toFloat() }
            setPadding(dp(14), dp(6), dp(14), dp(6))
        }
        startClock(time, date)
        val centre = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            addView(time)
            addView(date)
        }
        val right = LinearLayout(this).apply {
            gravity = Gravity.END or Gravity.CENTER_VERTICAL
            addView(pill)
        }
        return LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            addView(View(this@MainActivity), LinearLayout.LayoutParams(0, 0, 1f))
            addView(centre, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT))
            addView(right, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        }
    }

    /** Updates the clock every second, with the time and the date. */
    private fun startClock(time: TextView, date: TextView) {
        stopClock()
        val timeFormat = SimpleDateFormat("HH:mm:ss", Locale.ENGLISH)
        val dateFormat = SimpleDateFormat("EEE d MMM yyyy", Locale.ENGLISH)
        val tick = object : Runnable {
            override fun run() {
                val now = Date()
                time.text = timeFormat.format(now)
                date.text = dateFormat.format(now)
                ui.postDelayed(this, CLOCK_PERIOD_MS)
            }
        }
        clockTick = tick
        ui.post(tick)
    }

    /** Stops the clock when its screen is left. */
    private fun stopClock() {
        clockTick?.let { ui.removeCallbacks(it) }
        clockTick = null
    }

    /** Adds the views one below the other, with a space between them. */
    private fun LinearLayout.stack(vararg views: View) {
        views.forEachIndexed { index, view ->
            addView(view, LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
            ).apply { if (index > 0) topMargin = dp(12) })
        }
    }

    private fun title(text: String): TextView = TextView(this).apply {
        this.text = text
        textSize = 22f
        setTextColor(color(R.color.text))
    }

    /** The name of the app, in the accent colour, above the title of the connection form. */
    private fun appName(): TextView = TextView(this).apply {
        text = getString(R.string.app_name).uppercase(Locale.ENGLISH)
        textSize = 13f
        letterSpacing = 0.12f
        setTextColor(color(R.color.accent))
    }

    private fun body(text: String): TextView = TextView(this).apply {
        this.text = text
        textSize = 14f
        setTextColor(color(R.color.muted))
    }

    private fun field(hint: String, type: Int): EditText = EditText(this).apply {
        this.hint = hint
        inputType = type
        setSingleLine(true)
        setTextColor(color(R.color.text))
        setHintTextColor(color(R.color.muted))
        background = rounded(color(R.color.bg), color(R.color.line))
        setPadding(dp(14), dp(12), dp(14), dp(12))
    }

    /** A button: the accent colour for the action, the card colour with a line for the others. */
    private fun button(label: String, primary: Boolean, onClick: () -> Unit): Button = Button(this).apply {
        text = label
        isAllCaps = false
        setTextColor(color(if (primary) R.color.on_accent else R.color.text))
        background = if (primary) {
            rounded(color(R.color.accent), null)
        } else {
            rounded(color(R.color.card), color(R.color.line))
        }
        setOnClickListener { onClick() }
    }

    private fun showError(view: TextView, message: Int) {
        view.setText(message)
        view.visibility = View.VISIBLE
    }

    private fun rounded(fill: Int, stroke: Int?): GradientDrawable = GradientDrawable().apply {
        setColor(fill)
        cornerRadius = dp(10).toFloat()
        if (stroke != null) setStroke(dp(1), stroke)
    }

    private fun color(id: Int): Int = ContextCompat.getColor(this, id)

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private companion object {
        const val PREFS = "dashboard"
        const val KEY_HOST = "host"
        const val KEY_PORT = "port"
        const val MENU_CHANGE = 1
        // The PC must answer its health address within this time, or the app reports it unreachable.
        const val CONNECT_TIMEOUT_MS = 5000L
        const val DOT_PERIOD_MS = 300L
        const val CLOCK_PERIOD_MS = 1000L
    }
}
