package dashboard.android

import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Callable
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/**
 * Tells whether the PC answers at an address within a time limit.
 *
 * The WebView alone can wait a long time on a wrong address before it reports an error. This
 * check gives a short, fixed answer first: it must be called off the main thread, because it
 * blocks until the answer or the limit.
 */
object Reachability {

    /**
     * True when [url] answers with HTTP 200 within [timeoutMs] milliseconds, from the start of
     * the request to the end of the answer. Any error, or a slower answer, gives false.
     */
    fun answers(url: String, timeoutMs: Long): Boolean {
        val executor = Executors.newSingleThreadExecutor()
        return try {
            executor.submit(Callable { probe(url, timeoutMs.toInt()) }).get(timeoutMs, TimeUnit.MILLISECONDS)
        } catch (error: Exception) {
            // A timeout, a refused connection or an unreadable answer all mean: not reachable.
            false
        } finally {
            executor.shutdownNow()
        }
    }

    private fun probe(url: String, timeoutMs: Int): Boolean {
        val connection = URL(url).openConnection() as HttpURLConnection
        return try {
            connection.connectTimeout = timeoutMs
            connection.readTimeout = timeoutMs
            connection.requestMethod = "GET"
            connection.responseCode == HttpURLConnection.HTTP_OK
        } finally {
            connection.disconnect()
        }
    }
}
