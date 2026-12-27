// How the app names and finds a coding agent's session (Agents.kt), held to
// the dashboard's own rules (scripts/dashboard/agents.py, names.py) on the
// rows a controller sends: the app keeps no table of its own.
package org.aerieos.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class AgentsTest {
    // Rows as a controller's status carries them (agents_table): the first
    // one's pick is the space's own, a pack's agent comes last.
    private val rows = listOf(
        Agent("claude", "Claude", "Claude Code", listOf("opus", "sonnet"), listOf("low", "high"),
              modelKey = "model", effortKey = "effort", rides = false),
        Agent("codex", "ChatGPT", "Codex CLI", listOf("gpt-5.5"), listOf("low", "high")),
        Agent("copilot", "Copilot", "Copilot CLI"),
        Agent("dunlin", "Dunlin", "Dunlin CLI", listOf("dunlin-2")),
    )

    @Before fun adopt() { Agents.adopt(rows) }

    @Test fun theTableIsTheControllersRows() {
        assertEquals(listOf("claude", "codex", "copilot", "dunlin"), Agents.LIVE.map { it.id })
        assertEquals("ChatGPT", Agents.byId("codex")?.name)
        assertEquals("Dunlin", Agents.byId("dunlin")?.name)
        assertNull(Agents.byId("nobody"))
        assertEquals("claude", Agents.FIRST?.id)
        // A status that carries no table leaves this one as it was.
        Agents.adopt(null)
        assertEquals(4, Agents.LIVE.size)
        // A controller with no coding agent has a table, and none in it: the
        // one read before it has nothing left here.
        Agents.adopt(emptyList())
        assertEquals(emptyList<Agent>(), Agents.LIVE)
        assertNull(Agents.FIRST)
    }

    @Test fun anotherControllersSessionsAreReadByItsOwnAgents() {
        // The watch looks at every pairing: a session of an agent only the
        // other one has is found there, and the table in front stays.
        val theirs = listOf(Agent("plover", "Plover", "Plover CLI"))
        val running = setOf("claude-web", "plover-web")
        assertEquals(listOf("plover"), Agents.runningOn("", "web", running, theirs).map { it.first.id })
        assertEquals(listOf("claude"), Agents.runningOn("", "web", running).map { it.first.id })
        assertEquals(4, Agents.LIVE.size)
    }

    @Test fun aSessionIsNamedForItsAgentAsTmuxSpellsIt() {
        assertEquals("claude-alpha", Agents.sessionName("claude", "alpha"))
        assertEquals("codex-example_com", Agents.sessionName("codex", "example.com"))
        assertEquals("copilot-a_b", Agents.sessionName("copilot", "a:b"))
        // One the table does not hold is read as its first.
        assertEquals("claude-x", Agents.sessionName("nope", "x"))
    }

    @Test fun aSessionNameSaysWhoseItIs() {
        assertEquals("codex" to "web", Agents.ofSession("codex-web")?.let { it.first.id to it.second })
        assertEquals("copilot" to "web", Agents.ofName("u_1234abcd~copilot-web")?.let { it.first.id to it.second })
        assertEquals("dunlin" to "web", Agents.ofSession("dunlin-web~2")?.let { it.first.id to it.second })
        assertNull(Agents.ofSession("shell-web-1"))
        assertNull(Agents.ofSession("codex-"))
    }

    @Test fun anyAgentsSessionIsMineInTheTablesOrder() {
        val running = setOf("u_1234abcd~codex-web", "u_1234abcd~claude-web", "u_1234abcd~codex-other")
        val got = Agents.runningOn("u_1234abcd~", "web", running).map { it.first.id }
        assertEquals(listOf("claude", "codex"), got)
        assertEquals(listOf("codex"), Agents.runningOn("u_1234abcd~", "other", running).map { it.first.id })
        assertEquals(emptyList<String>(), Agents.runningOn("", "web", running).map { it.first.id })
    }

    @Test fun aSecondSessionOfAnAgentIsMineTooInItsOwnSlot() {
        assertEquals("claude-alpha~2", Agents.sessionName("claude", "alpha", 2))
        assertEquals("codex-example_com~9", Agents.sessionName("codex", "example.com", 9))
        assertEquals(1, Agents.slotOf("u_1234abcd~claude-web"))
        assertEquals(3, Agents.slotOf("u_1234abcd~claude-web~3"))
        // Said with its number past the first, as the page names a tab.
        val claude = Agents.byId("claude")!!
        assertEquals("Claude", Agents.slotName(claude, 1))
        assertEquals("Claude 2", Agents.slotName(claude, 2))
        // Every slot is found, and no other project's.
        val p = "u_1234abcd~"
        val running = setOf("${p}claude-web~2", "${p}claude-web~9", "${p}codex-web", "${p}claude-other~2", "claude-web~3")
        val got = Agents.runningOn(p, "web", running).map { it.second }
        // The first slots of all of them first, so the first here is the one
        // the server types a step into (names.running_session).
        assertEquals(listOf("${p}codex-web", "${p}claude-web~2", "${p}claude-web~9"), got)
    }

    @Test fun theTerminalArgumentNamesASlotPastTheFirst() {
        // After a resume and a pick, before the node and the boot: bb-tty
        // reads it by suffix once those two are off.
        assertEquals("claude:alpha:s:2", Agents.termArg("claude", "alpha", slot = 2))
        assertEquals("codex:alpha:r:abc:m:gpt-5.5:e:high:s:3:n:n_2:b:17.5",
                     Agents.termArg("codex", "alpha", resume = "abc", model = "gpt-5.5", effort = "high",
                                    node = "n_2", boot = "17.5", slot = 3))
    }

    @Test fun theTerminalArgumentCarriesAPickOnlyWhereItRides() {
        assertEquals("claude:alpha", Agents.termArg("claude", "alpha"))
        // The first's pick is the space's own, read by its launcher: never on the argument.
        assertEquals("claude:alpha:r:abc:n:n_1", Agents.termArg("claude", "alpha", resume = "abc", model = "opus", node = "n_1"))
        assertEquals("codex:alpha:m:gpt-5.5:e:high", Agents.termArg("codex", "alpha", model = "gpt-5.5", effort = "high"))
        assertEquals("copilot:alpha:r:s1:n:n_2", Agents.termArg("copilot", "alpha", resume = "s1", node = "n_2"))
        assertEquals("dunlin:alpha:m:dunlin-2", Agents.termArg("dunlin", "alpha", model = "dunlin-2"))
        assertEquals("codex:alpha:m:gpt-5.5:n:n_2:b:1792599490.38",
                     Agents.termArg("codex", "alpha", model = "gpt-5.5", node = "n_2", boot = "1792599490.38"))
    }

    @Test fun startOffersWhatTheNodeHasAndTheSpaceAllows() {
        // Only what the node has installed: no agent comes with a node, so
        // one that has none offers none, the table's first included.
        assertEquals(emptyList<String>(), Agents.offered(emptyList(), emptyList(), "claude").map { it.id })
        assertEquals(listOf("copilot", "codex"),
                     Agents.offered(listOf("codex", "copilot"), emptyList(), "copilot").map { it.id })
        assertEquals(listOf("copilot"),
                     Agents.offered(listOf("codex", "copilot"), listOf("codex"), "claude").map { it.id })
        assertEquals(listOf("claude", "codex"),
                     Agents.offered(listOf("codex", "claude"), emptyList(), "claude").map { it.id })
        // A space may switch the first off too, as long as one stays on.
        assertEquals(listOf("codex"), Agents.offered(listOf("codex"), listOf("claude"), "codex").map { it.id })
        assertTrue(Agents.offered(listOf("dunlin"), emptyList(), "dunlin").map { it.id }.contains("dunlin"))
    }

    @Test fun anAgentOfTheRoutersIsOfferedTheSpacesModels() {
        // One that reads its models from the space's router has no list of
        // its own: what the space may use is what it offers, none included.
        val open = Agent("open", "Any model", "Open CLI", routed = true)
        val router = listOf("anthropic/one", "local/two")
        assertEquals(router, Agents.modelsOf(open, router))
        assertEquals(emptyList<String>(), Agents.modelsOf(open, emptyList()))
        // Another's are its own, whatever the router has.
        assertEquals(listOf("gpt-5.5"), Agents.modelsOf(Agents.byId("codex")!!, router))
        assertEquals(emptyList<String>(), Agents.modelsOf(Agents.byId("copilot")!!, router))
    }

    @Test fun eachAgentsPickIsKeptUnderTheKeysItsRowNames() {
        assertEquals("model" to "effort", Agents.FIRST!!.let { it.modelKey to it.effortKey })
        assertEquals("codex_model" to "codex_effort", Agents.byId("codex")!!.let { it.modelKey to it.effortKey })
    }
}
