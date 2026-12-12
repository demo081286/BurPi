package io.github.demo081286.burpi

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class BurPiAddressTest {
    @Test
    fun normalizesWhatPeopleType() {
        assertEquals("http://192.168.1.50:8080/", BurPiAddress.normalize("192.168.1.50"))
        assertEquals("http://192.168.1.50:8080/", BurPiAddress.normalize("  192.168.1.50 "))
        assertEquals("http://192.168.1.50:8081/", BurPiAddress.normalize("192.168.1.50:8081"))
        assertEquals("http://10.0.0.5:8080/", BurPiAddress.normalize("http://10.0.0.5:8080/"))
        assertEquals("http://10.0.0.5:8080/", BurPiAddress.normalize("HTTP://10.0.0.5/settings"))
        assertEquals("http://burpi.local:8080/", BurPiAddress.normalize("BurPi.local"))
        assertEquals("http://[fe80::1]:8080/", BurPiAddress.normalize("fe80::1"))
        assertEquals("http://[fd00::5]:9000/", BurPiAddress.normalize("[fd00::5]:9000"))
    }

    @Test
    fun rejectsWhatIsNotAnAddress() {
        assertNull(BurPiAddress.normalize(""))
        assertNull(BurPiAddress.normalize("https://192.168.1.50"))
        assertNull(BurPiAddress.normalize("192.168.1.50:http"))
        assertNull(BurPiAddress.normalize("192.168.1.50:70000"))
        assertNull(BurPiAddress.normalize("user@192.168.1.50"))
        assertNull(BurPiAddress.normalize("my burpi"))
        assertNull(BurPiAddress.normalize("burpi..local"))
        assertNull(BurPiAddress.normalize("[zz::1]"))
    }

    @Test
    fun forHostAddsBracketsToIpv6() {
        assertEquals("http://192.168.1.7:8080/", BurPiAddress.forHost("192.168.1.7", 8080))
        assertEquals("http://[fe80::2]:8080/", BurPiAddress.forHost("fe80::2", 8080))
        assertEquals("192.168.1.7:8080", BurPiAddress.display("http://192.168.1.7:8080/"))
    }

    @Test
    fun onlyLocalAddressesCountAsLocal() {
        for (h in listOf("192.168.1.50", "10.1.2.3", "172.16.0.1", "172.31.255.1", "169.254.1.1", "127.0.0.1",
            "burpi", "raspberrypi.local", "burpi.lan", "pi.home.arpa", "[fe80::1]", "fd12::3", "::1")) {
            assertTrue(h, BurPiAddress.isLocal(h))
        }
        for (h in listOf("8.8.8.8", "172.32.0.1", "192.169.1.1", "example.com", "evil.local.example.com",
            "2001:db8::1", "1.2.3", "")) {
            assertFalse(h, BurPiAddress.isLocal(h))
        }
    }
}
