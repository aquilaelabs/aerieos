// A file's name from the dashboard is one part of a path inside the app's
// cache (Downloads.kt): whatever the dashboard spells, nothing lands above
// the folder it is written to.
package org.aerieos.app

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class DownloadsTest {
    @Test fun aNameIsKeptAsItIs() {
        assertEquals("aerieos-0.9.0-dev.6054.apk", safeName("aerieos-0.9.0-dev.6054.apk"))
        assertEquals("notes_v2.txt", safeName("notes_v2.txt"))
    }

    @Test fun aPathInANameIsOnePart() {
        assertEquals(".._.._shared_prefs_x", safeName("../../shared_prefs/x"))
        assertEquals("_data_data_org.aerieos.app_files_a.apk", safeName("/data/data/org.aerieos.app/files/a.apk"))
        assertEquals("a_b.apk", safeName("a\\b.apk"))
        for (name in listOf("../../shared_prefs/x", "/etc/hosts", "a/../../b", "..\\..\\x", "a\u0000b")) {
            val safe = safeName(name)
            assertFalse(name, safe.contains('/') || safe.contains('\\') || safe.contains('\u0000'))
            assertEquals(name, File("/cache/apk").path, File(File("/cache/apk"), safe).canonicalFile.parent)
        }
    }

    @Test fun aNameOfDotsOrOfNothingIsNoFolder() {
        for (name in listOf("", ".", "..", "...")) assertEquals("file", safeName(name))
    }

    @Test fun aLongNameKeepsItsEnd() {
        val safe = safeName("x".repeat(200) + ".apk")
        assertEquals(80, safe.length)
        assertEquals(".apk", safe.takeLast(4))
    }
}
