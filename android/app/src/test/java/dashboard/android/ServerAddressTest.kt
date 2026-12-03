package dashboard.android

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ServerAddressTest {

    @Test
    fun validHostAcceptsIpv4AndHostNames() {
        assertTrue(ServerAddress.isValidHost("192.168.0.42"))
        assertTrue(ServerAddress.isValidHost("  192.168.0.42 "))
        assertTrue(ServerAddress.isValidHost("desktop-cde"))
        assertTrue(ServerAddress.isValidHost("pc.local"))
    }

    @Test
    fun validHostRejectsEmptyOutOfRangeAndNonHostText() {
        assertFalse(ServerAddress.isValidHost(""))
        assertFalse(ServerAddress.isValidHost("   "))
        assertFalse(ServerAddress.isValidHost("192.168.1.300"))
        assertFalse(ServerAddress.isValidHost("http://192.168.0.42"))
        assertFalse(ServerAddress.isValidHost("192.168.0.42:9000"))
        assertFalse(ServerAddress.isValidHost("192.168.0.42/x"))
        assertFalse(ServerAddress.isValidHost("pc salon"))
    }

    @Test
    fun parsePortAcceptsNumbersFromOneToMax() {
        assertEquals(9000, ServerAddress.parsePort("9000"))
        assertEquals(80, ServerAddress.parsePort(" 80 "))
        assertEquals(65535, ServerAddress.parsePort("65535"))
    }

    @Test
    fun parsePortRejectsZeroTooLargeAndText() {
        assertNull(ServerAddress.parsePort("0"))
        assertNull(ServerAddress.parsePort("65536"))
        assertNull(ServerAddress.parsePort("abc"))
        assertNull(ServerAddress.parsePort(""))
    }

    @Test
    fun urlIsBuiltFromHostAndPort() {
        assertEquals("http://192.168.0.42:9000", ServerAddress.url("192.168.0.42", 9000))
        assertEquals("http://192.168.0.42:9000", ServerAddress.url(" 192.168.0.42 ", 9000))
    }

    @Test
    fun healthUrlIsTheHealthPathOfTheService() {
        assertEquals("http://192.168.0.42:9000/health", ServerAddress.healthUrl("http://192.168.0.42:9000"))
    }

    @Test
    fun sameServiceMatchesSchemeHostAndPort() {
        assertTrue(ServerAddress.isSameService("http://pc:9000", "http://pc:9000/settings"))
        assertTrue(ServerAddress.isSameService("http://PC:9000", "http://pc:9000/"))
    }

    @Test
    fun sameServiceRejectsOtherHostsPortsAndSchemes() {
        assertFalse(ServerAddress.isSameService("http://pc:9000", "https://example.com/"))
        assertFalse(ServerAddress.isSameService("http://pc:9000", "http://pc:8080/"))
        assertFalse(ServerAddress.isSameService("http://pc:9000", "https://pc:9000/"))
    }
}
