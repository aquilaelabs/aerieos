// Where the watch puts its notes (WatchService.kt), each kind inside the room
// it has, and which sessions it says have come free.
package org.aerieos.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class WatchTest {
    private fun turn(key: String, working: Boolean = false, testing: Boolean = false, waits: Boolean = true, alone: Boolean = true) =
        Turn(key, "web", "Web", "Claude", working, "the login page", testing, waits, alone)

    @Test fun eachSessionOfASpaceHasANoteOfItsOwn() {
        val notes = listOf("claude-web@n_1", "claude-web~2@n_1", "claude-web@n_2", "codex-web@n_1").map { Watch.turnNote(1_000_000, it) }
        assertEquals(notes.size, notes.toSet().size)
        for (n in notes) assertTrue("$n", n in 1_000_000 + Watch.ID_TURN_BASE until 1_000_000 + Watch.ID_ONGOING_BASE)
        assertNotEquals(Watch.turnNote(0, "claude-web@n_1"), Watch.turnNote(1_000_000, "claude-web@n_1"))
    }

    @Test fun aSessionIsBusyOnItsTurnAndWhileItsTestsAreWaitedFor() {
        assertTrue(turn("a", working = true).busy(emptySet()))
        assertFalse(turn("a").busy(setOf("a")))
        // The only one there: the run going is its own, seen working or not.
        assertTrue(turn("a", testing = true).busy(emptySet()))
        // ...unless a new ask cuts into a run, and then it can take one.
        assertFalse(turn("a", testing = true, waits = false).busy(setOf("a")))
    }

    @Test fun anothersTestRunIsNotOneThatWasWaitingAllAlong() {
        // Two on the space, and a run that names neither: the one that was
        // busy at the last look has it, and the idle one stays idle.
        val last = setOf("a")
        val a = turn("a", testing = true, alone = false)
        val b = turn("b", testing = true, alone = false)
        assertTrue(a.busy(last)); assertTrue(a.tests(last))
        assertFalse(b.busy(last)); assertFalse(b.tests(last))
        // One on a turn of its own through it does not claim the run after.
        assertFalse(turn("b", working = true, testing = true, alone = false).tests(setOf("b")))
    }

    @Test fun aNoteSaysWhatTheSessionWasOn() {
        assertEquals("the login page", turn("a").said(false))
        assertEquals("its tests finished: the login page", turn("a").said(true))
        assertEquals("the login page", turn("a", waits = false).said(true))
        assertEquals("tests are running, and a new ask cuts into them: the login page", turn("a", testing = true, waits = false).said(false))
        // With several, whose run it is is not known, and is not said.
        assertEquals("tests are running on the space: the login page", turn("a", testing = true, waits = false, alone = false).said(false))
        assertEquals("the space's tests finished: the login page", turn("a", alone = false).said(true))
        assertEquals("it finished what it was on", turn("a").copy(task = "").said(false))
    }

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
