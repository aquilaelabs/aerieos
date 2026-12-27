// A node's state and its presses in the dashboard's words (Screens.kt): the
// stored state is draining, and what a person reads is paused.
package org.aerieos.app

import org.aerieos.app.ui.nodeSaid
import org.aerieos.app.ui.nodeWord
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class NodeWordsTest {
    @Test fun aPausedNodeSaysSoWhetherOrNotItAnswers() {
        assertEquals("paused", nodeWord("draining", true))
        assertEquals("paused · not answering", nodeWord("draining", false))
        assertEquals("live", nodeWord("online", true))
        assertEquals("pending", nodeWord("pending", false))
    }

    @Test fun aPressIsAnsweredWithoutTheStoredWord() {
        for (action in listOf("drain", "online")) assertFalse(nodeSaid(action), nodeSaid(action).contains(action))
        assertEquals("lock: done", nodeSaid("lock"))
    }
}
