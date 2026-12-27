// How long a receiver waits on its work (WatchService.kt, within): the wait
// ends on time whatever the work is stuck in, and the work goes on.
package org.aerieos.app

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
}
