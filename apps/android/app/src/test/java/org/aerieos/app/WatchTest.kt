// Where the watch puts an ask's note (WatchService.kt): inside the room the
// asks have, whatever the ask's number has grown to.
package org.aerieos.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class WatchTest {
    @Test fun anAsksNoteStaysInTheAsksOwnRoom() {
        assertEquals(1003, Watch.askNote(0, 3))
        // Each pairing's notes are a million apart.
        assertEquals(1_001_003, Watch.askNote(1_000_000, 3))
        // An ask's number goes on for as long as the controller keeps its
        // record: one past the room comes round inside it, and never lands
        // on the note of a session that came free, four thousand on.
        for (id in listOf(1, 3999, 4000, 4001, 250_000, Int.MAX_VALUE))
            assertTrue("$id", Watch.askNote(0, id) in Watch.ID_ASK_BASE until Watch.ID_TURN_BASE)
        assertEquals(Watch.askNote(0, 1), Watch.askNote(0, 4001))
    }
}
