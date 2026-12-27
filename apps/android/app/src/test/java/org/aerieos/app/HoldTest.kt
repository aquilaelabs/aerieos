// How long a receiver waits on its work (WatchService.kt, within and
// heldFor): the wait ends on time whatever the work is stuck in, the
// broadcast is let go then, and the work goes on and says how it ended.
package org.aerieos.app

import java.net.SocketTimeoutException
import java.util.concurrent.CountDownLatch
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class HoldTest {
    @Test(timeout = 10_000) fun theWaitEndsWhileTheWorkGoesOn() {
        // Blocked as a request is on a dashboard that does not answer: the
        // latch opens only after the wait has ended.
        val answer = CountDownLatch(1)
        val work = CoroutineScope(Dispatchers.IO).async { answer.await(); "Paired and connected" }
        assertNull(runBlocking { within(50, work) })
        answer.countDown()
        assertEquals("Paired and connected", runBlocking { work.await() })
    }

    @Test(timeout = 10_000) fun workThatEndsInTimeIsAnswered() {
        val work = CoroutineScope(Dispatchers.IO).async { "Could not pair: refused" }
        assertEquals("Could not pair: refused", runBlocking { within(5_000, work) })
    }

    @Test(timeout = 10_000) fun aSlowAnswerLetsTheBroadcastGoAndIsSaidWhenItLands() {
        // The answer comes only once the broadcast has been let go, so a
        // receiver that held it for the answer would never end here.
        val happened = mutableListOf<String>()
        val answer = CountDownLatch(1)
        val work = CoroutineScope(Dispatchers.IO).async { answer.await(); "Denied" }
        runBlocking { heldFor(50, work, NO_ANSWER_YET, { happened += it }) { happened += "let go"; answer.countDown() } }
        assertEquals(listOf(NO_ANSWER_YET, "let go", "Denied"), happened)
    }

    @Test(timeout = 10_000) fun anAnswerInTimeIsSaidOnce() {
        val happened = mutableListOf<String>()
        val work = CoroutineScope(Dispatchers.IO).async { "Denied" }
        runBlocking { heldFor(5_000, work, NO_ANSWER_YET, { happened += it }) { happened += "let go" } }
        assertEquals(listOf("Denied", "let go"), happened)
    }

    @Test fun aDashboardThatNeverAnsweredIsSaidInWords() {
        assertEquals("the dashboard took too long to answer; open the app to answer there", heldWhy(SocketTimeoutException("timeout")))
        assertEquals("no such ask", heldWhy(ApiError(400, "no such ask")))
    }
}
