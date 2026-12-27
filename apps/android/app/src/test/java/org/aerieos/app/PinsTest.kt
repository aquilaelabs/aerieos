// What a sign-in asks about a dashboard's certificate (Pins.kt): the key's
// words, which the dashboard's Profile page writes the same way
// (unit/test_tls.py holds the same vector), and when the person is asked.
package org.aerieos.app

import java.util.Base64
import org.junit.Assert.assertEquals
import org.junit.Test

class PinsTest {
    private fun pin(first: Int) = "sha256//" + Base64.getEncoder().encodeToString(ByteArray(32) { (first + it).toByte() })

    @Test fun theKeysWordsAreTheDashboards() {
        assertEquals("0001 0203 0405 0607\n0809 0A0B 0C0D 0E0F", Pins.words(pin(0)))
        assertEquals("F0F1 F2F3 F4F5 F6F7\nF8F9 FAFB FCFD FEFF", Pins.words(pin(0xF0)))
        assertEquals("", Pins.words(Pins.CA))
        assertEquals("", Pins.words(""))
    }

    @Test fun aKeyNobodyVouchesForIsAskedAbout() {
        assertEquals(Pins.Ask.FIRST, Pins.asks(pin(0), ""))
        // ...once: the same sign-in goes on, its second factor included.
        assertEquals(Pins.Ask.NOTHING, Pins.asks(pin(0), "", yes = pin(0)))
        assertEquals(Pins.Ask.FIRST, Pins.asks(pin(1), "", yes = pin(0)))
    }

    @Test fun anotherKeyThanTheOneSignedInToIsSaidToHaveChanged() {
        assertEquals(Pins.Ask.NOTHING, Pins.asks(pin(0), pin(0)))
        assertEquals(Pins.Ask.CHANGED, Pins.asks(pin(1), pin(0)))
        // An address the authorities vouched for, and no longer do.
        assertEquals(Pins.Ask.CHANGED, Pins.asks(pin(1), Pins.CA))
    }

    @Test fun nothingIsAskedWhereThereIsNoKeyToCompare() {
        assertEquals(Pins.Ask.NOTHING, Pins.asks(Pins.CA, ""))
        assertEquals(Pins.Ask.NOTHING, Pins.asks(Pins.CA, pin(0)))
        assertEquals(Pins.Ask.NOTHING, Pins.asks("", ""))
    }
}
