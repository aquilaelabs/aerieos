// A node's state and its presses in the dashboard's words (Screens.kt): the
// stored state is draining, and what a person reads is paused.
package org.aerieos.app

import org.aerieos.app.ui.nodeSaid
import org.aerieos.app.ui.nodeState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class NodeWordsTest {
    @Test fun aNodeSetToTakeWorkIsOnlineOnlyWhileItAnswers() {
        assertEquals("online" to "ok", nodeState("online", "agent", true))
        assertEquals("not answering" to "bad", nodeState("online", "agent", false))
        // One with no agent has none to answer, and is not late.
        assertEquals("online" to "ok", nodeState("online", "local", false))
    }

    @Test fun aPausedNodeSaysSoWhetherOrNotItAnswers() {
        assertEquals("paused" to "warn", nodeState("draining", "agent", true))
        assertEquals("paused · not answering" to "warn", nodeState("draining", "agent", false))
    }

    @Test fun oneNotEnrolledYetIsWaitedFor() {
        assertEquals("waiting for enrollment" to "note", nodeState("pending", "agent", false))
        assertEquals("disabled · not answering" to "", nodeState("disabled", "agent", false))
    }

    @Test fun aPressIsAnsweredWithoutTheStoredWord() {
        for (action in listOf("drain", "online")) assertFalse(nodeSaid(action), nodeSaid(action).contains(action))
        assertEquals("lock: done", nodeSaid("lock"))
    }
}
