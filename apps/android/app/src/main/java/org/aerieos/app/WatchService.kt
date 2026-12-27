// The watch: what the dashboard's bell shows, as notifications. The app
// asks /api/status and /api/phone and posts what is new: a session asking
// for the phone or for root, with Approve and Deny on the notification
// itself; a notebook holding a session's changes; a session of the
// account's own coming free to take a message, timed by its project's
// During-a-test-run setting; a node whose agent is
// behind or out of window, or whose Claude Code is behind. No push service:
// the dashboard is on somebody's own network, reached directly or over a
// tailnet, and asking it from here is what needs nobody's account and no
// key in the repository.
//
// Not a foreground service any more (23 Sep). Android hangs a persistent
// notification on one, and that note put a dot on the app's icon that read
// as something needing attention when nothing did. Instead the app asks on
// its own clock while it is open, and an inexact alarm asks about once a
// minute while it is not, delivered to WatchReceiver with no service and
// nothing in the shade between questions. Doze can hold an alarm back for
// some minutes on a phone left alone; a question that cannot wait is one
// the dashboard's bell also carries.
package org.aerieos.app

import android.app.AlarmManager
import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.SystemClock
import androidx.core.app.NotificationCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject

object Watch {
    const val ID_PENDING = 2
    const val ID_ATTENTION = 3
    const val ID_INVITES = 4
    const val ID_LOCKED = 6
    const val ID_TURN_BASE = 5000
    const val ID_ASK_BASE = 1000
    const val ID_ONGOING_BASE = 20000
    const val ID_PENDING_BASE = 90000
    // In the background, no oftener than this: an inexact alarm is batched
    // by the system anyway, and a phone in a pocket is not a dashboard tab.
    const val BACKGROUND_MIN_S = 60L

    /** One round: ask, and post what is new. Called from the open app on
     *  its own clock and from the alarm's receiver in the background. */
    suspend fun tick(context: Context, api: Api, store: Store, p: Pairing) {
        val nm = context.getSystemService(NotificationManager::class.java)
        val mem = store.memory(p.id)
        // Each pairing's notes in a slot of ids of its own, and
        // named for it once there is more than one.
        val base = slotBase(p)
        val from = if (store.pairings.size > 1) "${p.label}: " else ""
        val ph = api.phone()
        val asks = ph.arr("asks")
        // An ask is the one of its moment, not of its number alone: a
        // number can be another ask's after the controller is set up again
        // from a backup, and a note kept by number then stood for a command
        // its reader never saw.
        val seen = mem.notifiedAsks.toMutableSet()
        val live = asks.map { askKey(it) }.toSet()
        val numbers = asks.map { it.int("id") }.toSet()
        for (a in asks) {
            if (askKey(a) in seen) continue
            nm.notify(askNote(base, a.int("id")), askNotification(context, a, p, from))
            seen.add(askKey(a))
        }
        // An ask that was answered elsewhere, or expired, leaves the shade
        // (one whose number a later ask has is that ask's note now).
        for (gone in seen - live) {
            gone.substringBefore("@").toIntOrNull()?.let { if (it !in numbers) nm.cancel(askNote(base, it)) }
        }
        mem.notifiedAsks = seen.intersect(live)

        // What stays on while it lasts: a session allowed to drive your
        // phone without asking. Tapping it ends it: the session asking every
        // time again.
        val up = mutableSetOf<String>()
        for (n in ph.arr("nodes")) {
            if (!n.bool("mine")) continue
            val node = n.str("id")
            for (g in n.arr("trust")) {
                val key = "${p.id}|trust|$node|${g.str("project")}|${g.str("asker_uid")}"
                up.add(key)
                nm.notify(base + ongoingId(key), ongoingNote(context, key,
                    from + "${g.str("asker").ifBlank { "A" }}'s sessions in ${g.str("project")} drive your phone",
                    "Allowed for the session, without asking. Tap to be asked every time again",
                    EndReceiver.intent(context, p, key, "trust", node, g.str("project"), g.str("asker_uid"))))
            }
        }
        for (gone in mem.ongoing - up) nm.cancel(base + ongoingId(gone))
        mem.ongoing = up

        val st = api.look()
        // This dashboard's own agents, for the notes below. The screens'
        // table is the one in front's, so another's is not left in it.
        val table = agentRows(st)
        if (p.id == store.pairing?.id) Agents.adopt(table)
        // Changes a session has waiting, a note for each space naming them,
        // with Approve and Deny for exactly the ones it names: one that
        // arrives after the note is shown is never answered from it unseen.
        val waiting = st.arr("projects").filter { it.int("pending") > 0 }
        val pendKey = waiting.joinToString(",") { "${it.str("name")}:${it.int("pending")}" }
        if (pendKey != mem.lastPending) {
            nm.cancel(base + ID_PENDING)          // the one note for them all, from before
            val now = waiting.map { it.str("name") }.toSet()
            for (gone in mem.lastPending.split(",").map { it.substringBeforeLast(":") }.filter { it.isNotBlank() && it !in now })
                nm.cancel(base + pendingId(gone))
            for (w in waiting) {
                val name = w.str("name")
                val label = w.str("label").ifBlank { name }
                val rows = runCatching { api.pending(name).arr("pending").filter { !it.bool("settled") } }.getOrDefault(emptyList())
                val ids = rows.map { it.str("id") }
                val lines = rows.take(5).joinToString("\n") { "${it.str("kind")}: ${it.str("summary")}" } +
                    (if (rows.size > 5) "\nand ${rows.size - 5} more" else "")
                val b = NotificationCompat.Builder(context, App.CH_NOTE)
                    .setSmallIcon(R.drawable.ic_stat_bb)
                    .setContentTitle(from + "${w.int("pending")} waiting for your approval in $label")
                    .setContentText(lines.substringBefore("\n"))
                    .setStyle(NotificationCompat.BigTextStyle().bigText(lines))
                    .setContentIntent(openApp(context, "approvals", p))
                    .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
                    .setAutoCancel(true)
                // Answered from an unlocked phone, as an ask is: these two
                // were the only answers a locked screen gave, and a house
                // rule or a build command is among what they land.
                if (ids.isNotEmpty())
                    b.addAction(NotificationCompat.Action.Builder(0, "Deny", PendingReceiver.intent(context, p, name, false, ids))
                            .setAuthenticationRequired(true).build())
                     .addAction(NotificationCompat.Action.Builder(0, "Approve", PendingReceiver.intent(context, p, name, true, ids))
                            .setAuthenticationRequired(true).build())
                nm.notify(base + pendingId(name), b.build())
            }
            mem.lastPending = pendKey
        }
        // An invitation to a project, or a project offered to this account:
        // Accept and Decline are on the Approvals screen, as in the bell.
        val invites = st.arr("invites")
        val invKey = invites.joinToString(",") { it.str("id") }
        if (invKey != mem.lastInvites) {
            if (invites.isEmpty()) nm.cancel(base + ID_INVITES)
            else nm.notify(base + ID_INVITES, NotificationCompat.Builder(context, App.CH_NOTE)
                .setSmallIcon(R.drawable.ic_stat_bb)
                .setContentTitle(from + (if (invites.size == 1) inviteLine(invites[0]) else "${invites.size} invitations to spaces"))
                .setContentText("Accept or Decline on Approvals")
                .setContentIntent(openApp(context, "approvals", p))
                .setAutoCancel(true)
                .build())
            mem.lastInvites = invKey
        }
        // A turn finished: a session of the account's own that was busy at
        // the last look and can take a message now. Told once, on the
        // change; a session already waiting when the watch first looks is
        // not news. What "busy" is follows the project's During-a-test-run
        // setting: where a new ask cuts into a run
        // (restart), a session that put its tests in the background and
        // handed the turn back can be interrupted, so it is waiting; where a
        // new ask waits for the run (wait), the note waits for the run too,
        // and comes when the tests finish. The run itself is what `aerie test`
        // reports to the dashboard (the project's `testing`).
        // Every session of the account's own, any agent's in any slot and on
        // any node, each with a note of its own that names it, as the bell
        // has a row for each session that asks.
        val prefix = st.str("tmux_prefix")
        val rows = st.arr("sessions").groupBy { it.str("name") }
        val own = st.arr("projects").flatMap { space ->
            val project = space.str("name")
            val mine = Agents.runningOn(prefix, project, rows.keys, table ?: Agents.LIVE)
                .flatMap { (a, name) -> rows.getValue(name).map { a to it } }
            mine.map { (a, row) ->
                val name = row.str("name")
                // Two of one name are one agent's on two nodes: told apart by where.
                val where = if (rows.getValue(name).size > 1) " on ${row.str("node").ifBlank { "the controller" }}" else ""
                Turn(key = "$name@${row.str("node_id")}", project = project, label = space.str("label").ifBlank { project },
                     who = Agents.slotName(a, Agents.slotOf(name)) + where,
                     working = row.obj("claude").str("state") == "working", task = row.obj("claude").str("task"),
                     testing = space.optJSONObject("testing") != null,
                     waits = space.obj("prefs").str("test_change") != "restart", alone = mine.size == 1)
            }
        }
        val last = mem.lastWorking
        val ran = mem.lastTesting
        for (t in own) {
            if (t.busy(last)) { nm.cancel(turnNote(base, t.key)); continue }
            if (t.key !in last || !store.turns) continue
            val text = t.said(t.key in ran)
            nm.notify(turnNote(base, t.key), NotificationCompat.Builder(context, App.CH_NOTE)
                .setSmallIcon(R.drawable.ic_stat_bb)
                .setContentTitle(from + "${t.label}: ${t.who} is waiting on you")
                .setContentText(text)
                .setStyle(NotificationCompat.BigTextStyle().bigText(text))
                .setContentIntent(openApp(context, "project/${t.project}", p))
                .setAutoCancel(true)
                .build())
        }
        mem.lastWorking = own.filter { it.busy(last) }.map { it.key }.toSet()
        mem.lastTesting = own.filter { it.tests(last) }.map { it.key }.toSet()
        // Nodes that need attention: an agent behind or out of window, or
        // toolchains behind what is out, Claude Code among them.
        val att = st.arr("attention")
        // The server names the projects on the node as a list.
        val attKey = att.joinToString(",") { "${it.str("kind")}:${it.str("id")}${it.strs("projects").joinToString("+")}:${it.str("to")}${
            it.arr("tools").joinToString("+") { t -> t.str("name") + "@" + t.str("to") }}" }
        if (attKey != mem.lastAttention) {
            if (att.isEmpty()) nm.cancel(base + ID_ATTENTION)
            else {
                val red = att.any { it.bool("window") }
                nm.notify(base + ID_ATTENTION, NotificationCompat.Builder(context, App.CH_NOTE)
                    .setSmallIcon(R.drawable.ic_stat_bb)
                    .setContentTitle(from + (if (red) "Work is stopped on a node" else "A node needs attention"))
                    .setContentText(att.joinToString("; ") { attentionLine(it) })
                    .setStyle(NotificationCompat.BigTextStyle().bigText(att.joinToString("\n") { attentionLine(it) }))
                    .setContentIntent(openApp(context, "nodes", p))
                    .setAutoCancel(true)
                    .build())
            }
            mem.lastAttention = attKey
        }
    }

    /** The password changed, or the account went: asking on would be a
     *  refused request every minute for good, and the person would never
     *  learn why the questions stopped arriving. That pairing is forgotten
     *  and said; the others go on, and the watch stops only with the last. */
    fun signedOut(context: Context, p: Pairing) {
        val store = Store(context)
        store.forget(p.id)
        context.getSystemService(NotificationManager::class.java).notify(slotBase(p) + ID_ATTENTION,
            NotificationCompat.Builder(context, App.CH_NOTE)
                .setSmallIcon(R.drawable.ic_stat_bb)
                .setContentTitle("${p.label} no longer accepts this sign-in")
                .setContentText("Open the app and sign in to it again" +
                    (if (store.signedIn) "" else "; the watch has stopped until you do"))
                // More is where another is signed in to; with none left the
                // app opens on its sign-in by itself. The note names no
                // pairing: its own is the one just forgotten.
                .setContentIntent(openApp(context, if (store.signedIn) "more" else ""))
                .setAutoCancel(true)
                .build())
        if (!store.signedIn) { stop(context); Live.stop(context) }
    }

    /** One round over every pairing. A refused sign-in forgets that
     *  pairing; anything else is one missed round for it. */
    suspend fun tickAll(context: Context, store: Store) {
        for (p in store.pairings) {
            try { tick(context, store.api(p), store, p) }
            catch (e: ApiError) { if (e.status == 401 || e.status == 403) signedOut(context, p) }
            catch (e: Exception) { /* a missed round; the next one asks again */ }
        }
    }

    /** Where a pairing's notification ids start: a million apart, so two
     *  dashboards' asks with the same number are two notes. */
    fun slotBase(p: Pairing) = p.slot * 1_000_000

    fun ongoingId(key: String) = ID_ONGOING_BASE + (key.hashCode() and 0xffff)

    fun pendingId(project: String) = ID_PENDING_BASE + (project.hashCode() and 0xfff)

    /** An ask as the watch remembers it: its number and its moment. */
    fun askKey(a: JSONObject) = "${a.int("id")}@${a.optLong("at")}"

    /** An ask's note: its number inside the room the asks have, since the
     *  numbers go on for as long as the controller keeps its record and the
     *  next kind of note starts four thousand on. */
    fun askNote(base: Int, id: Int) = base + ID_ASK_BASE + Math.floorMod(id, ID_TURN_BASE - ID_ASK_BASE)

    /** A session's note that it came free, by its key (Turn): inside the room
     *  between the asks' notes and the ongoing ones. */
    fun turnNote(base: Int, key: String) = base + ID_TURN_BASE + Math.floorMod(key.hashCode(), ID_ONGOING_BASE - ID_TURN_BASE)

    /** Nothing is answered from a locked phone. From Android 12 the system
     *  asks for the unlock before a press on a note's action reaches its
     *  receiver (setAuthenticationRequired, on every action here); before
     *  that there is no such thing to set, and a press on the lock screen
     *  came straight through: root on a node, a release or a push allowed
     *  by whoever held the phone. True when it is locked, with a note that
     *  says to unlock it; what was pressed stays in the shade to answer
     *  then. A phone with no lock set is never locked, and opens anyway. */
    fun lockedSaid(context: Context, p: Pairing): Boolean {
        val km = context.getSystemService(KeyguardManager::class.java)
        if (km == null || !km.isDeviceLocked) return false
        context.getSystemService(NotificationManager::class.java).notify(slotBase(p) + ID_LOCKED,
            NotificationCompat.Builder(context, App.CH_NOTE)
                .setSmallIcon(R.drawable.ic_stat_bb)
                .setContentTitle("Unlock the phone to answer")
                .setContentText("Nothing was answered: the note is still here")
                .setAutoCancel(true)
                .setTimeoutAfter(20_000)
                .build())
        return true
    }

    private fun ongoingNote(context: Context, key: String, title: String, text: String,
                            end: PendingIntent): Notification =
        NotificationCompat.Builder(context, App.CH_HELD)
            .setSmallIcon(R.drawable.ic_stat_bb)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setColor(0xFFD29922.toInt())
            .setContentIntent(end)
            .addAction(NotificationCompat.Action.Builder(0,
                "Ask every time", end)
                .setAuthenticationRequired(true).build())
            .build()

    private fun askNotification(context: Context, a: JSONObject, p: Pairing, from: String): Notification {
        val id = a.int("id")
        val at = a.optLong("at")
        val kind = a.str("kind")
        val who = a.str("asker").ifBlank { a.str("project").ifBlank { "a session" } }
        val text = "${a.str("why")}\n${askCommand(a)}\n$who's session in ${a.str("project")}"
        return NotificationCompat.Builder(context, App.CH_ASK)
            .setSmallIcon(R.drawable.ic_stat_bb)
            .setContentTitle(from + askTitle(a) + ": needs your answer")
            .setContentText(a.str("why"))
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_MESSAGE)
            .setColor(if (kind == "root") 0xFFE5534B.toInt() else 0xFFD29922.toInt())
            .setContentIntent(openApp(context, "approvals", p))
            // Root on a node is not granted from a locked phone: the
            // actions need the device unlocked (asked by the system from
            // Android 12, by the receiver before it: lockedSaid), and the
            // lock screen shows that an answer is wanted, not the command.
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setPublicVersion(NotificationCompat.Builder(context, App.CH_ASK)
                .setSmallIcon(R.drawable.ic_stat_bb)
                .setContentTitle("A session needs your answer")
                .setContentText("Unlock to see what it asks")
                .build())
            .addAction(NotificationCompat.Action.Builder(0, "Deny", DecideReceiver.intent(context, p, id, false, at = at))
                .setAuthenticationRequired(true).build())
            .apply {
                // The rest of this session's phone commands without asking.
                if (kind == "phone")
                    addAction(NotificationCompat.Action.Builder(0, "This session",
                        DecideReceiver.intent(context, p, id, true, session = true, at = at))
                        .setAuthenticationRequired(true).build())
            }
            .addAction(NotificationCompat.Action.Builder(0, "Approve", DecideReceiver.intent(context, p, id, true, at = at))
                .setAuthenticationRequired(true).build())
            .setAutoCancel(true)
            .build()
    }

    /** The background half: the next alarm, from now. Idempotent, so the
     *  app's start, a reboot and every receiver round all call it. */
    fun startIfWanted(context: Context) {
        val store = Store(context)
        if (!store.signedIn || !store.watch) { stop(context); return }
        val every = maxOf(store.pollSeconds.toLong(), BACKGROUND_MIN_S) * 1000
        val am = context.getSystemService(AlarmManager::class.java)
        // Inexact, and allowed while idle: no permission to ask for, and
        // the system batches it with the phone's other work.
        am.setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP,
            SystemClock.elapsedRealtime() + every, alarm(context))
    }

    fun stop(context: Context) {
        context.getSystemService(AlarmManager::class.java).cancel(alarm(context))
    }

    private fun alarm(context: Context): PendingIntent =
        PendingIntent.getBroadcast(context, 7, Intent(context, WatchReceiver::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)

    /** What a press on a note opens: the app on `screen`, of the dashboard
     *  the note is from (`p`), or as it stands where it is of none. */
    fun openApp(context: Context, screen: String = "", p: Pairing? = null): PendingIntent {
        val i = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP
            if (screen.isNotEmpty()) putExtra("screen", screen)
            if (p != null) putExtra("pairing", p.id)
        }
        // An intent's extras do not tell two apart, so the number does: the
        // same screen of two dashboards is two of these.
        return PendingIntent.getActivity(context, "${p?.id ?: ""} $screen".hashCode(), i,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    }

    // Each kind the bell draws (page-bell.js attRow), in one line: a node
    // whose agent is behind (red when out of window, where work is
    // stopped), toolchains and coding agents behind what is out, a release
    // that cannot be signed, a node short of room, a container or nginx
    // update, a session the update held, a copy that did not happen and a
    // sign-in read by something else. A kind this build does not know is
    // said by its kind and node, never as an agent's version sentence.
    fun attentionLine(a: JSONObject): String = when (a.str("kind")) {
        // Toolchains behind what is out on a node (API 9), and the coding
        // agents' own (the Agents page's): one line per node.
        // A coding agent's update ends its own sessions on the node, which
        // each tool of the row says (`sessions`).
        "toolchain", "agents" -> "${a.str("node")}: " + a.arr("tools").joinToString(", ") {
            "${it.str("label")} ${it.str("from").ifBlank { "?" }} → ${it.str("to").let { v -> if (v == "newer") "a newer version" else v }}" +
                (if (a.str("kind") == "agents" && it.optInt("sessions") > 0)
                     " (updating it ends its ${it.optInt("sessions")} session${if (it.optInt("sessions") == 1) "" else "s"} there)" else "") }
        "release-sign" -> if (a.bool("bad")) "${a.str("tag")}'s APK in ${a.str("project")} is not signed: ${a.str("why")}"
                          else "${a.str("project")}'s next release cannot be signed: ${a.str("why")}"
        // The rest of the bell's own rows, in its words (server._attention_words).
        "git-unlinked" -> "${a.str("project")} has no git access: ${a.str("why")}"
        "project-leftover" -> "${a.str("project")} can be deleted: ${a.str("why")}"
        "schedule" -> "${a.str("name").ifBlank { "A schedule" }}: ${if (a.bool("bad")) "its run did not work" else "a run was skipped"}"
        "two-factor" -> if (a.bool("required")) "A role of yours requires two-factor sign-in" else "Turn on two-factor sign-in"
        "token-reuse" -> "${a.str("node")}'s credential was used from a copy: every token of that node is revoked"
        "acme" -> "${if (a.bool("bad")) "No certificate" else "A certificate"} for ${a.str("host")} on ${a.str("node")}"
        "scan" -> "${if (a.str("what") == "failed") "Scan failed" else "Scanner update"} on ${a.str("node")}"
        // A release short of a file its project lists.
        "release-files" -> "${a.str("tag")} of ${a.str("project")} is missing a file: ${a.str("why")}"
        "room" -> "${a.str("node")} is running short of room: " + (a.arr("short").map {
                if (it.has("used_pct") && !it.isNull("used_pct")) "${it.str("what")} has been ${it.optInt("used_pct")}% used for ten minutes"
                else "${it.str("what")} has ${it.str("free_gb")} GB free of ${it.str("total_gb")} GB" } +
            (if (a.has("mem") && !a.isNull("mem")) listOf("its memory has been ${a.optInt("mem")}% used for ten minutes") else emptyList()))
            .joinToString("; ")
        "image" -> "${a.arr("containers").size} container update${if (a.arr("containers").size == 1) "" else "s"} on ${a.str("node")}"
        "nginx" -> "nginx update on ${a.str("node")}"
        "held" -> "A session in ${a.str("project")} stopped for the update"
        "relocate" -> "Copying or moving ${a.str("name")} did not happen: ${a.str("why")}"
        "token-read" -> "A sign-in on ${a.str("node")} was read: treat it as copied and end it at the provider"
        "agent", "" -> "${a.str("node")} runs agent ${a.str("from")}; the controller ships ${a.str("to")}" +
            (if (a.bool("window")) " (out of window, work there is stopped)" else "")
        else -> "The dashboard's bell has a ${a.str("kind").replace('-', ' ')} notice" +
            a.str("node").ifBlank { a.str("project") }.let { if (it.isBlank()) "" else " for $it" }
    }

    // What an ask is, in the words the dashboard's bell uses for the same
    // kinds (page-bell.js askTag): the phone, root on a node, a rebuild of a
    // dev instance, a container to be made and the rest. Shared with the
    // Approvals screen so the notification and the row agree. A kind this
    // build does not know is said as a request, never as the phone's: a
    // tool's install, a schedule and a deploy were each titled "The phone
    // on NODE" over a command said to be adb's, with Approve beside it.
    fun inviteLine(i: JSONObject): String =
        if (i.str("kind") == "owner") "${i.str("by").ifBlank { "Somebody" }} offers you ${i.str("project")}"
        else "${i.str("by").ifBlank { "Somebody" }} invited you to ${i.str("project")}"

    fun askTitle(a: JSONObject): String = when (a.str("kind")) {
        "root" -> "Root on ${a.str("node_name")}"
        "rebuild" -> "Rebuild in ${a.str("project").ifBlank { "a space" }}"
        "container" -> "Container ${a.str("name")} on ${a.str("node_name").ifBlank { "the default node" }}"
        // Signing: asked of the project's owner.
        "sign" -> "Sign a build of ${a.str("project").ifBlank { "a space" }}"
        "sign-key" -> "A signing key change in ${a.str("project").ifBlank { "a space" }}"
        "release" -> "Release ${a.str("project").ifBlank { "a space" }} ${a.str("tag")}"
        "release-edit" -> "Edit the ${a.str("tag")} release of ${a.str("project").ifBlank { "a space" }}"
        "release-remove" -> "Remove files from the ${a.str("tag")} release of ${a.str("project").ifBlank { "a space" }}"
        "release-sign" -> "Sign the release APKs of ${a.str("project").ifBlank { "a space" }} again"
        // A release taken back with its tag, always its owner's answer.
        "release-withdraw" -> "Withdraw the ${a.str("tag")} release of ${a.str("project").ifBlank { "a space" }} and its tag"
        // A push held for the lines in it that look like a secret.
        "push" -> "A push from ${a.str("project").ifBlank { "a space" }} looks sensitive"
        // A session's suites on its space's test node.
        "tests" -> "Run the tests of ${a.str("project").ifBlank { "a space" }} on ${a.str("node_name")}"
        // A VM a session asks to make, start or remove, under its
        // project's Make VMs setting.
        "vm" -> "A VM in ${a.str("project").ifBlank { "a space" }}"
        // A tool a session asked for: which one, and the node Approve installs it on.
        "pack" -> "Install ${a.str("name").ifBlank { "a tool" }} on ${a.str("node_name").ifBlank { "its node" }}"
        // A schedule a session asked for: when it would run and what each run does.
        "schedule" -> "${a.str("words").ifBlank { "A schedule" }.replaceFirstChar { it.uppercase() }}, ${a.str("said").ifBlank { "an action" }} in ${
            a.str("project").ifBlank { "a space" }}" + a.str("node_name").let { if (it.isBlank()) "" else " on $it" }
        // A deploy to one of the space's Kubernetes environments, or its roll back.
        "deploy" -> (if (a.strs("cmd").getOrNull(1) == "rollback") "Roll back " else "Deploy to ") +
            a.str("env").ifBlank { "an environment" } + " in ${a.str("project").ifBlank { "a space" }}" +
            (if (a.bool("production")) ", production" else "")
        "phone", "" -> "The phone on ${a.str("node_name")}"
        else -> "A request from ${a.str("project").ifBlank { "a session" }}"
    }
    fun askCommand(a: JSONObject): String = when (a.str("kind")) {
        "root" -> "# "
        "tests" -> "$ "
        "rebuild", "container", "sign", "sign-key", "release", "release-edit", "release-remove", "release-withdraw", "release-sign", "push", "pack", "vm",
        "schedule", "deploy" -> "aerie "
        "phone", "" -> "adb "
        else -> ""
    } + a.strs("cmd").joinToString(" ")
}

/** What a press on a note asks of the app: a screen ("approvals",
 *  "project/NAME", "" for none) and the pairing the note is from, "" for one
 *  that is of no dashboard in particular (Watch.openApp). */
data class Asked(val screen: String = "", val pairing: String = "") {
    /** The pairing to have in front for it: the note's own, of the ones
     *  signed in to (`paired`), or the one there `now` where it names none.
     *  Null where its own has been forgotten since, whose screen no other
     *  dashboard has. */
    fun front(now: String, paired: List<String>): String? =
        if (pairing.isEmpty()) now else pairing.takeIf { it in paired }

    /** The app's route to its screen, "" for one it has none for. */
    val route: String get() = if (screen.startsWith("project/") || screen in SCREENS) screen else ""

    companion object {
        val SCREENS = setOf("approvals", "nodes", "more", "phone")
    }
}

/** One running session of the account's own, as the watch weighs it: what it
 *  is remembered by (`key`: its name and its node), the project and how that
 *  is said, which session it is (`who`: Claude 2), whether it is on a turn and
 *  what its last one was. `testing` is a test run going on the project, and
 *  `waits` whether a new ask there waits for one (During a test run); `alone`
 *  is the account's only session there. */
data class Turn(val key: String, val project: String, val label: String, val who: String, val working: Boolean, val task: String,
                val testing: Boolean, val waits: Boolean, val alone: Boolean) {
    /** Its turn handed back, and kept by the test run until that ends. The
     *  run is the project's and names no session: one session there is the one
     *  it is for, and of several, it keeps the ones that were busy at the
     *  last look (`last`), never one that was waiting before it began. */
    private fun kept(last: Set<String>) = testing && waits && !working && (alone || key in last)

    fun busy(last: Set<String>) = working || kept(last)

    /** Whether the run going is taken as this session's, for its note after. */
    fun tests(last: Set<String>) = testing && (alone || kept(last))

    /** What its note says under its name: `ran` is that it was kept by a run,
     *  or had one going, at the last look. Whose run it was is said only
     *  where there is one session it could be. */
    fun said(ran: Boolean): String {
        val what = task.ifBlank { "it finished what it was on" }
        return when {
            testing && alone -> "tests are running, and a new ask cuts into them: $what"
            testing -> "tests are running on the space: $what"
            waits && ran && alone -> "its tests finished: $what"
            waits && ran -> "the space's tests finished: $what"
            else -> what
        }
    }
}

// How long a receiver may hold its broadcast open for a request. Android
// gives a broadcast ten seconds and then says the app is not responding
// (wait or close, when the app is on screen): a dashboard that takes fifteen
// to answer would be that dialog, on every round. Past this the broadcast is
// let go, and the request goes on without it.
const val HOLD_MS = 8_000L

/** What `work` answers within `ms`, or null while it is still going: the
 *  wait ends then and the work does not. A request is a blocking call, which
 *  a timeout around it cannot cut short, so the work is one of its own that
 *  is only waited on here. */
suspend fun <T : Any> within(ms: Long, work: Deferred<T>): T? = withTimeoutOrNull(ms) { work.await() }

/** Waits `ms` for the words `work` ends in and says them (`say`), then lets
 *  go of what waits (`letGo`). Where it is still going by then, `still` is
 *  said in their place, and they follow once it has ended. */
suspend fun heldFor(ms: Long, work: Deferred<String>, still: String, say: (String) -> Unit, letGo: () -> Unit) {
    val said = within(ms, work)
    say(said ?: still)
    letGo()
    if (said == null) say(work.await())
}

/** A press on a note, answered without opening the app: `work` is what it
 *  asks for and answers in words, held to HOLD_MS of the broadcast's time. */
fun BroadcastReceiver.answering(still: String, say: (String) -> Unit, work: suspend () -> String) {
    val pending = goAsync()
    val going = CoroutineScope(Dispatchers.IO).async { work() }
    Thread { runBlocking { heldFor(HOLD_MS, going, still, say) { pending.finish() } } }.start()
}

/** What an answering receiver says at HOLD_MS, before the answer is known. */
const val NO_ANSWER_YET = "No answer from the dashboard yet"

/** Why an answer did not go, in words: a dashboard that did not answer at
 *  all, or the error's own. */
fun heldWhy(e: Exception): String =
    if (e is java.net.SocketTimeoutException) "the dashboard took too long to answer; open the app to answer there"
    else e.message ?: "no answer"

// The alarm's other end: one round, then the next alarm. goAsync keeps the
// process alive for the two requests, for HOLD_MS at most; a round the
// dashboard holds up longer goes on without the broadcast, and no second one
// starts beside it, which would post the same note twice.
class WatchReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext
        val store = Store(app)
        if (!store.signedIn || !store.watch) { Watch.stop(app); return }
        if (round?.isActive == true) { Watch.startIfWanted(app); return }
        val pending = goAsync()
        val going = CoroutineScope(Dispatchers.IO).async { Watch.tickAll(app, store) }
        round = going
        Thread {
            try {
                runBlocking { within(HOLD_MS, going) }
            } finally {
                Watch.startIfWanted(app)
                pending.finish()
            }
        }.start()
    }

    private companion object { @Volatile var round: Job? = null }
}

// Approve or Deny from the notification: one POST, the note cleared, and a
// short note of the answer, and the person never had to open the app.
class DecideReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val id = intent.getIntExtra("id", 0)
        val at = intent.getLongExtra("at", 0L)
        val allow = intent.getBooleanExtra("allow", false)
        val session = intent.getBooleanExtra("session", false)
        val store = Store(context)
        val p = store.pairing(intent.getStringExtra("pairing") ?: "") ?: return
        if (Watch.lockedSaid(context, p)) return
        val base = Watch.slotBase(p)
        val nm = context.getSystemService(NotificationManager::class.java)
        nm.cancel(Watch.askNote(base, id))
        val api = store.api(p)
        answering(NO_ANSWER_YET, say = { said ->
            nm.notify(Watch.askNote(base, id), NotificationCompat.Builder(context, App.CH_NOTE)
                .setSmallIcon(R.drawable.ic_stat_bb)
                .setContentTitle(said)
                .setContentIntent(Watch.openApp(context, "approvals", p))
                .setAutoCancel(true)
                .setTimeoutAfter(20_000)
                .build())
        }) {
            try {
                api.decide(id, allow, session, at)
                if (session) "Allowed for this session" else if (allow) "Allowed: the node is running it" else "Denied"
            } catch (e: Exception) {
                "Could not answer: ${heldWhy(e)}"
            }
        }
    }

    companion object {
        fun intent(context: Context, p: Pairing, id: Int, allow: Boolean, session: Boolean = false, at: Long = 0L): PendingIntent {
            val i = Intent(context, DecideReceiver::class.java).apply {
                putExtra("id", id); putExtra("allow", allow); putExtra("session", session); putExtra("pairing", p.id)
                putExtra("at", at)
            }
            return PendingIntent.getBroadcast(context, (Watch.slotBase(p) + id) * 3 + (if (session) 2 else if (allow) 1 else 0), i,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        }
    }
}

// Approve or Deny pressed on a space's note of held changes: the changes it
// named, answered in one POST, the note cleared and the answer said.
class PendingReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val project = intent.getStringExtra("project") ?: return
        val allow = intent.getBooleanExtra("allow", false)
        val ids = intent.getStringArrayExtra("ids")?.toList() ?: return
        val store = Store(context)
        val p = store.pairing(intent.getStringExtra("pairing") ?: "") ?: return
        if (Watch.lockedSaid(context, p)) return
        val id = Watch.slotBase(p) + Watch.pendingId(project)
        val nm = context.getSystemService(NotificationManager::class.java)
        nm.cancel(id)
        val api = store.api(p)
        answering(NO_ANSWER_YET, say = { said ->
            nm.notify(id, NotificationCompat.Builder(context, App.CH_NOTE)
                .setSmallIcon(R.drawable.ic_stat_bb)
                .setContentTitle(said)
                .setContentIntent(Watch.openApp(context, "approvals", p))
                .setAutoCancel(true)
                .setTimeoutAfter(20_000)
                .build())
        }) {
            try {
                api.pendingAct(project, allow, ids)
                (if (allow) "Approved" else "Denied") + " in $project"
            } catch (e: Exception) {
                "Could not answer: ${heldWhy(e)}"
            }
        }
    }

    companion object {
        fun intent(context: Context, p: Pairing, project: String, allow: Boolean, ids: List<String>): PendingIntent {
            val i = Intent(context, PendingReceiver::class.java).apply {
                putExtra("project", project); putExtra("allow", allow); putExtra("ids", ids.toTypedArray()); putExtra("pairing", p.id)
            }
            return PendingIntent.getBroadcast(context, (Watch.slotBase(p) + Watch.pendingId(project)) * 2 + (if (allow) 1 else 0), i,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        }
    }
}

// Ending what an ongoing note stands for, from the note: a session allowed
// asking every time again. One POST, the note gone, and a short note of the
// answer.
class EndReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val key = intent.getStringExtra("key") ?: return
        val what = intent.getStringExtra("what") ?: return
        val node = intent.getStringExtra("node") ?: return
        val nm = context.getSystemService(NotificationManager::class.java)
        val store = Store(context)
        val p = store.pairing(intent.getStringExtra("pairing") ?: "") ?: return
        if (Watch.lockedSaid(context, p)) return
        val api = store.api(p)
        answering(NO_ANSWER_YET, say = { said ->
            nm.notify(Watch.slotBase(p) + Watch.ongoingId(key) + 1, NotificationCompat.Builder(context, App.CH_NOTE)
                .setSmallIcon(R.drawable.ic_stat_bb)
                .setContentTitle(said)
                .setContentIntent(Watch.openApp(context, p = p))
                .setAutoCancel(true)
                .setTimeoutAfter(20_000)
                .build())
        }) {
            try {
                api.phoneUntrust(node, intent.getStringExtra("project") ?: "",
                                 intent.getStringExtra("asker") ?: "")
                nm.cancel(Watch.slotBase(p) + Watch.ongoingId(key))
                store.memory(p.id).let { it.ongoing = it.ongoing - key }
                "Asking every time again"
            } catch (e: Exception) {
                "Could not end it: ${heldWhy(e)}"
            }
        }
    }

    companion object {
        fun intent(context: Context, p: Pairing, key: String, what: String, node: String,
                   project: String = "", asker: String = ""): PendingIntent {
            val i = Intent(context, EndReceiver::class.java).apply {
                putExtra("key", key); putExtra("what", what); putExtra("node", node)
                putExtra("project", project); putExtra("asker", asker); putExtra("pairing", p.id)
            }
            return PendingIntent.getBroadcast(context, Watch.slotBase(p) + Watch.ongoingId(key), i,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        }
    }
}
