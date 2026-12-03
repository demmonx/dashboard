package dashboard.android

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class LanScanTest {

    @Test
    fun hostsOfCoversTheWholeSubnetExceptTheDevice() {
        val hosts = LanScan.hostsOf("192.168.1.18")
        assertEquals(253, hosts.size)
        assertEquals("192.168.1.1", hosts.first())
        assertEquals("192.168.1.254", hosts.last())
        assertFalse(hosts.contains("192.168.1.18"))
    }

    @Test
    fun hostsOfIsEmptyForAnythingButAnIpv4Address() {
        assertTrue(LanScan.hostsOf("fe80::1").isEmpty())
        assertTrue(LanScan.hostsOf("192.168.1").isEmpty())
    }

    @Test
    fun hostnameOfReadsTheNameOfADashboardAnswer() {
        assertEquals("DESKTOP-CDE", LanScan.hostnameOf("{\"status\": \"ok\", \"hostname\": \"DESKTOP-CDE\"}"))
        assertEquals("pc", LanScan.hostnameOf("{\"status\":\"ok\",\"hostname\":\"pc\"}"))
    }

    @Test
    fun hostnameOfRefusesAnswersThatAreNotTheDashboards() {
        // Another service on port 9000 answers something else: it must not be listed.
        assertNull(LanScan.hostnameOf("<html>Portainer</html>"))
        assertNull(LanScan.hostnameOf("{\"status\": \"error\", \"hostname\": \"x\"}"))
        assertNull(LanScan.hostnameOf("{\"status\": \"ok\"}"))
        assertNull(LanScan.hostnameOf(""))
    }

    @Test
    fun scanStopsAtOnceWhenAskedTo() {
        // With the stop already requested, no address is probed, so nothing is found.
        val found = LanScan.scan(listOf("192.0.2.1", "192.0.2.2"), 9000, shouldStop = { true }, onFound = {})
        assertEquals(0, found)
    }
}
