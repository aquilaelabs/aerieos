// What a press on a note opens (WatchService.kt, Asked): the dashboard the
// note is from, put in front first, and the screen it names there.
package org.aerieos.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class AskedTest {
    private val paired = listOf("p1", "p2")

    @Test fun aNotesOwnDashboardIsPutInFront() {
        assertEquals("p2", Asked("approvals", "p2").front("p1", paired))
        assertEquals("p1", Asked("approvals", "p1").front("p1", paired))
        // One that names none leaves the one in front.
        assertEquals("p1", Asked("approvals").front("p1", paired))
        assertEquals("p1", Asked().front("p1", paired))
    }

    @Test fun aForgottenDashboardsNoteGoesNowhereOnAnother() {
        assertNull(Asked("project/web", "p9").front("p1", paired))
    }

    @Test fun aScreenIsARouteTheAppHas() {
        // Each one a note asks for: More is the one of a sign-in refused.
        for (s in listOf("approvals", "nodes", "more", "phone", "project/web")) assertEquals(s, Asked(s).route)
        assertEquals("", Asked("").route)
        assertEquals("", Asked("elsewhere").route)
    }
}
