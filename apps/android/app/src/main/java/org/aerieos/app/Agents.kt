// The coding agents a session may run, as the app reads them: the rows the
// controller sends with its status (agents_table: the dashboard's own table,
// scripts/dashboard/agents.py page_rows, the shipped agents and the ones
// packs bring), and the names their sessions and terminals go by. The app
// keeps no list of its own: an agent a pack brought, or a model the vetted
// catalog corrected, is here as soon as the controller says it. Every place
// that asks "is mine running" asks here, by the agent-neutral rule
// names.py's running_session keeps: any live agent's, the table's first first.
//
// Plain Kotlin with no Android in it, so the unit tests read it as it is.
package org.aerieos.app

/** One coding agent: its table key, the name a person reads, the program,
 *  the models and efforts Start's step offers for it, the /api/prefs keys
 *  this account's kept model and effort are under, and whether a pick rides
 *  its terminal's argument (an agent whose pick is the space's own is read
 *  by its launcher instead), whether its sign-in is one the dashboard
 *  makes and keeps a record of (another signs in in its own terminal, or
 *  to nobody, and is never said to be not signed in), and whether its
 *  models are the space's model router's rather than a list of its own. */
data class Agent(val id: String, val name: String, val product: String,
                 val models: List<String> = emptyList(), val efforts: List<String> = emptyList(),
                 val modelKey: String = "${id}_model", val effortKey: String = "${id}_effort",
                 val rides: Boolean = true, val signsIn: Boolean = true, val routed: Boolean = false)

object Agents {
    /** The live agents as the controller in front last said them, its table's
     *  first first; empty until a status has been read. */
    @Volatile var LIVE: List<Agent> = emptyList()
        private set

    /** The controller's rows taken as the table: nothing is kept of an
     *  earlier one, so a controller with no coding agent leaves none here.
     *  Null, a status that carries no table, leaves what is here. */
    fun adopt(rows: List<Agent>?) {
        if (rows != null) LIVE = rows
    }

    fun byId(id: String?): Agent? = LIVE.firstOrNull { it.id == id }
    /** The one a name or an argument that names no agent is read as. */
    val FIRST: Agent? get() = LIVE.firstOrNull()

    /** What tmux will call a session asked for under this name: it rewrites
     *  `.` and `:` to `_` and says nothing (names.tmux_name). */
    fun tmuxName(s: String) = s.replace(Regex("[.:]"), "_")

    /** The session an agent's conversation on a project runs in, before the
     *  account prefix (agents.session_name): `codex-PROJECT`, and
     *  `codex-PROJECT~2` for a second one there, a slot of its own. */
    fun sessionName(agentId: String, project: String, slot: Int = 1) =
        tmuxName("${(byId(agentId) ?: FIRST)?.id ?: agentId}-$project") + tail(slot)

    /** The most sessions of one agent a person may have on one project
     *  (agents.MAX_SLOTS), and how a name carries one past the first. */
    const val MAX_SLOTS = 9
    private val SLOT = Regex("~([2-9])$")
    private fun tail(slot: Int) = if (slot > 1) "~$slot" else ""

    /** Which slot a session name is: 1 for `claude-alpha`, 2 for
     *  `claude-alpha~2` (agents.slot_of). */
    fun slotOf(name: String): Int = SLOT.find(name)?.groupValues?.get(1)?.toInt() ?: 1

    /** An agent's session as a person reads it: Claude, and Claude 2 for
     *  its second (the page's agentSlotName). */
    fun slotName(a: Agent, slot: Int) = a.name + if (slot > 1) " $slot" else ""

    /** (agent, stem) for a session name with its account prefix off, or
     *  null for a shell or anything else (agents.of_session). A second
     *  slot's `~2` is not part of the stem: it is the same project. */
    fun ofSession(base: String): Pair<Agent, String>? = LIVE.firstNotNullOfOrNull { a ->
        if (base.startsWith(a.id + "-") && base.length > a.id.length + 1)
            base.substring(a.id.length + 1).replace(SLOT, "").takeIf { it.isNotEmpty() }?.let { a to it }
        else null
    }

    /** The same for a full name, an account's prefix (`u_1234abcd~`) and
     *  all, as a roadmap's `session` or a status row names it. */
    fun ofName(name: String): Pair<Agent, String>? = ofSession(name.replace(Regex("^u_[0-9a-f]{8}~"), ""))

    /** This account's session names on a project, every live agent's in
     *  every slot, the first slots first and in the table's order
     *  (names.agent_sessions): what a look for "mine" has to try. `table`
     *  is another controller's agents, for a look at one not in front. */
    fun ownNames(prefix: String, project: String, table: List<Agent> = LIVE): List<Pair<Agent, String>> =
        (1..MAX_SLOTS).flatMap { n -> table.map { it to prefix + tmuxName("${it.id}-$project") + tail(n) } }

    /** Which of this account's agents has a session running on the project,
     *  in that order (names.running_session, which sends to the first):
     *  `running` is the set of full session names the status lists. */
    fun runningOn(prefix: String, project: String, running: Set<String>, table: List<Agent> = LIVE): List<Pair<Agent, String>> =
        ownNames(prefix, project, table).filter { it.second in running }

    /** The terminal argument that opens (and so starts) an agent's session
     *  on a project, as the page's launchClaude and launchAgent build it:
     *  `codex:PROJECT`, then `:r:ID` to resume a conversation, `:m:` and
     *  `:e:` for a model and effort that ride it (bb-tty holds them to the
     *  agent's own lists; an agent whose pick is the space's has it read by
     *  its launcher instead), `:s:N` for a slot past the first, `:n:NODE`
     *  where the project runs on several nodes, and last `:b:BOOT`, the boot
     *  of the machine it is opened for (the page's bootFor): bb-tty starts a
     *  session only for an argument carrying the boot it is running now, so
     *  a tab reconnecting after a restart never starts one by itself. */
    fun termArg(agentId: String, project: String, resume: String = "", model: String = "",
                effort: String = "", node: String = "", boot: String = "", slot: Int = 1): String {
        val a = byId(agentId) ?: FIRST
        val me = if (a?.rides == false) "" else
            (if (model.isNotBlank()) ":m:$model" else "") + (if (effort.isNotBlank()) ":e:$effort" else "")
        return "${a?.id ?: agentId}:$project" + (if (resume.isNotBlank()) ":r:$resume" else "") + me +
            (if (slot > 1) ":s:$slot" else "") + (if (node.isNotBlank()) ":n:$node" else "") + (if (boot.isNotBlank()) ":b:$boot" else "")
    }

    /** The models an agent may be started on in a space: its own list, or
     *  for one that reads them from the space's model router, that router's
     *  (`router`, the project row's), none where no router allows the space
     *  (the page's agentOffers). */
    fun modelsOf(a: Agent, router: List<String>): List<String> = if (a.routed) router else a.models

    /** The agents a project's Start offers on one node, its default first:
     *  the ones the node has installed (`installed`, the node row's
     *  `agents`), none the project has switched off. */
    fun offered(installed: List<String>, off: List<String>, first: String): List<Agent> =
        LIVE.filter { it.id in installed && it.id !in off }
            .sortedBy { if (it.id == first) 0 else 1 }
}
