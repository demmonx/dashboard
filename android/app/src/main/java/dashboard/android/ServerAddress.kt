package dashboard.android

import java.net.URI

/**
 * The address of the dashboard service on the PC: an IP address (or host name) and a port.
 *
 * The user only types those two; the page address is always built here, so that it has the
 * same form every time. Kept apart from the Activity so the rules can be unit tested on the JVM.
 */
object ServerAddress {

    /** The port the API listens on by default (see DEFAULT_PORT in metrics_api.py). */
    const val DEFAULT_PORT = 9000

    private val IPV4 = Regex("""\d{1,3}(\.\d{1,3}){3}""")
    // Labels of letters, digits and dashes, separated by dots, as in a DNS name.
    private val HOST_NAME = Regex("""[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*""")

    /**
     * True for an IPv4 address (each part 0 to 255) or a host name. A scheme, a port or a path
     * is refused: those are not part of the host, and the port is typed in its own field.
     */
    fun isValidHost(input: String): Boolean {
        val host = input.trim()
        if (IPV4.matches(host)) return host.split('.').all { it.toInt() in 0..255 }
        return HOST_NAME.matches(host)
    }

    /** The port as a number from 1 to 65535, or null when the text is not one. */
    fun parsePort(input: String): Int? {
        val port = input.trim().toIntOrNull() ?: return null
        return if (port in 1..65535) port else null
    }

    /** The address of the service, without a trailing slash: "http://host:port". */
    fun url(host: String, port: Int): String = "http://${host.trim()}:$port"

    /** The health address of the service: it needs no pairing, so it answers any client. */
    fun healthUrl(address: String): String = "$address/health"

    /**
     * True when a link leads to the same service as [server], so that it is opened in the
     * app rather than in another browser. Compares the scheme, host and port.
     */
    fun isSameService(server: String, link: String): Boolean {
        val base = try { URI(server) } catch (error: Exception) { return false }
        val target = try { URI(link) } catch (error: Exception) { return false }
        return base.scheme.equals(target.scheme, ignoreCase = true) &&
            base.host.equals(target.host, ignoreCase = true) &&
            base.port == target.port
    }
}
