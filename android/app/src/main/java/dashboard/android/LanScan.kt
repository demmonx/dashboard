package dashboard.android

import java.net.HttpURLConnection
import java.net.Inet4Address
import java.net.NetworkInterface
import java.net.URL
import java.util.Collections
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger

/**
 * Finds the dashboard services on the local network, by asking every address of the /24 subnet
 * for the health answer of the API on the chosen port.
 *
 * ICMP (ping) is not used: a PC can drop pings and still answer on its port, and only the port
 * tells whether the dashboard runs there. The pure rules (which addresses, which answer) are
 * plain functions so that they can be tested on the JVM.
 */
object LanScan {

    /** One dashboard found on the network: its address and the PC name it reports. */
    data class Host(val address: String, val hostname: String)

    // A short wait per address: a PC on the local network answers in milliseconds, and the whole
    // subnet must be covered in a few seconds.
    private const val PROBE_TIMEOUT_MS = 800
    // Enough parallel probes to cover 254 addresses in a few rounds, few enough not to flood the
    // tablet's Wi-Fi.
    private const val THREADS = 48
    // The health answer is a few dozen bytes; a larger body is not the dashboard's.
    private const val MAX_BODY = 1024

    // The health answer is {"status": "ok", "hostname": "..."}; the spaces are optional.
    private val STATUS_OK = Regex("\"status\"\\s*:\\s*\"ok\"")
    private val HOSTNAME = Regex("\"hostname\"\\s*:\\s*\"([^\"]+)\"")

    /** The IPv4 address of this device on a local network, or null when there is none. */
    fun localIpv4(): String? {
        val interfaces = try {
            Collections.list(NetworkInterface.getNetworkInterfaces())
        } catch (error: Exception) {
            emptyList<NetworkInterface>()
        }
        for (interfaceOf in interfaces) {
            if (!interfaceOf.isUp || interfaceOf.isLoopback) continue
            for (address in Collections.list(interfaceOf.inetAddresses)) {
                if (address is Inet4Address && address.isSiteLocalAddress) return address.hostAddress
            }
        }
        return null
    }

    /**
     * The 254 host addresses of the /24 subnet that [localIp] belongs to, without [localIp]
     * itself. Empty when [localIp] is not a dotted IPv4 address.
     */
    fun hostsOf(localIp: String): List<String> {
        val parts = localIp.split('.')
        if (parts.size != 4) return emptyList()
        val prefix = parts.take(3).joinToString(".")
        return (1..254).map { "$prefix.$it" }.filter { it != localIp }
    }

    /** The PC name in the body of a health answer, or null when the body is not the dashboard's. */
    fun hostnameOf(body: String): String? {
        if (!STATUS_OK.containsMatchIn(body)) return null
        return HOSTNAME.find(body)?.groupValues?.get(1)
    }

    /**
     * Probes every address in [hosts] on [port] and calls [onFound] for each dashboard. Blocks
     * until all probes end, or until [shouldStop] answers true (the remaining probes are then
     * skipped). Returns the number of dashboards found.
     */
    fun scan(hosts: List<String>, port: Int, shouldStop: () -> Boolean, onFound: (Host) -> Unit): Int {
        val pool = Executors.newFixedThreadPool(THREADS)
        val found = AtomicInteger(0)
        try {
            val probes = hosts.map { host ->
                pool.submit(Runnable {
                    if (shouldStop()) return@Runnable
                    val hostname = probe(host, port) ?: return@Runnable
                    if (!shouldStop()) {
                        found.incrementAndGet()
                        onFound(Host(host, hostname))
                    }
                })
            }
            probes.forEach { it.get() }
        } finally {
            pool.shutdownNow()
        }
        return found.get()
    }

    /** The PC name of the dashboard at [host]:[port], or null when nothing relevant answers. */
    private fun probe(host: String, port: Int): String? {
        val connection = try {
            URL("http://$host:$port/health").openConnection() as HttpURLConnection
        } catch (error: Exception) {
            return null
        }
        return try {
            connection.connectTimeout = PROBE_TIMEOUT_MS
            connection.readTimeout = PROBE_TIMEOUT_MS
            if (connection.responseCode != HttpURLConnection.HTTP_OK) return null
            val buffer = ByteArray(MAX_BODY)
            val read = connection.inputStream.use { it.read(buffer) }
            if (read <= 0) null else hostnameOf(String(buffer, 0, read, Charsets.UTF_8))
        } catch (error: Exception) {
            // A closed port, a timeout or a non-HTTP answer: nothing to list.
            null
        } finally {
            connection.disconnect()
        }
    }
}
