// The dashboard's API, as the app speaks it: the phone's own device token
// on every request, traded for the person's password once at sign-in
// (a pairing made before it sends the password, Basic, until it is
// traded), the connection held to what the phone kept of the dashboard's
// certificate (Pins), JSON in and out, one place that knows the server's
// address. Kept to the platform's own HTTP client and
// org.json so the app carries no networking stack of its own. The surface
// it calls is small, and android/api-surface.json names every path here.
package org.aerieos.app

import android.util.Base64
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import javax.net.ssl.HttpsURLConnection

/** A refusal with the dashboard's sentence; `secondFactor` where a sign-in
 *  wants the account's code. */
class ApiError(val status: Int, message: String, val secondFactor: Boolean = false) : IOException(message)

/** What a sign-in hands the phone: its own token, and whose it is. */
data class SignedIn(val token: String, val account: String)

class Api(val base: String, private val user: String, private val password: String,
          private val token: String = "", val pin: String = "") {

    private fun open(path: String, method: String): HttpURLConnection {
        val url = URL(base.trimEnd('/') + path)
        val c = url.openConnection() as HttpURLConnection
        if (c is HttpsURLConnection) Pins.hold(c, pin)
        c.requestMethod = method
        c.connectTimeout = 15_000
        c.readTimeout = 60_000
        c.instanceFollowRedirects = false
        if (token.isNotBlank()) {
            c.setRequestProperty("Authorization", "Bearer $token")
        } else if (user.isNotBlank()) {
            val cred = Base64.encodeToString("$user:$password".toByteArray(), Base64.NO_WRAP)
            c.setRequestProperty("Authorization", "Basic $cred")
        }
        c.setRequestProperty("Accept", "application/json")
        c.setRequestProperty("User-Agent", "AerieOS-app/${BuildConfig.VERSION_NAME} api/${BuildConfig.TARGET_API}")
        return c
    }

    private fun readJson(c: HttpURLConnection): JSONObject {
        val status = c.responseCode
        val stream = if (status < 400) c.inputStream else c.errorStream
        val text = stream?.bufferedReader()?.use { it.readText() } ?: ""
        val obj = try { JSONObject(text) } catch (e: Exception) { JSONObject() }
        if (status >= 400) {
            throw ApiError(status, obj.optString("error").ifBlank { "HTTP $status" }, obj.optBoolean("second_factor", false))
        }
        return obj
    }

    suspend fun get(path: String): JSONObject = withContext(Dispatchers.IO) {
        val c = open(path, "GET")
        try { readJson(c) } finally { c.disconnect() }
    }

    suspend fun post(path: String, body: JSONObject): JSONObject = withContext(Dispatchers.IO) { postNow(path, body) }

    private fun postNow(path: String, body: JSONObject): JSONObject {
        val c = open(path, "POST")
        c.doOutput = true
        c.setRequestProperty("Content-Type", "application/json")
        try {
            c.outputStream.use { it.write(body.toString().toByteArray()) }
            return readJson(c)
        } finally { c.disconnect() }
    }

    // ---- the surface, one function per path the app uses -------------------
    // The agents a session may run ride the status (agents_table): taken as
    // the app's table at every read, so it keeps none of its own. The table
    // is the dashboard in front's, which is the one the screens ask; the
    // watch reads every pairing's, and looks without taking it.
    suspend fun status() = look().also { Agents.adopt(agentRows(it)) }
    suspend fun look() = get("/api/status")
    suspend fun meta() = get("/api/meta")
    suspend fun phone() = get("/api/phone")
    // Held by the dashboard until this account's asks or grants move,
    // or about 45 s; `since` is the last token it answered.
    suspend fun phoneWait(since: String) = get("/api/phone/wait?since=${enc(since)}")
    // This phone, connected from the phone itself: the
    // Phone tab's own actions, for the node the person picks.
    suspend fun phonePair(node: String, ip: String, port: Int, code: String) =
        post("/api/phone", json("action" to "pair", "node" to node, "ip" to ip, "port" to port, "code" to code))
    suspend fun phoneConnect(node: String, ip: String, port: Int?) =
        post("/api/phone", json("action" to "connect", "node" to node, "ip" to ip, "port" to port))
    // An invitation to a project, answered (membership.py).
    suspend fun invite(id: Int, accept: Boolean) =
        post("/api/members", json("action" to (if (accept) "accept" else "decline"), "id" to id))
    // `session`: Allow for this session, the rest of that session's phone
    // commands run without asking until it is taken back.
    // `at`: the moment of the ask this answers, as it was shown. The server
    // refuses an answer for an ask of another moment, so what was read is
    // what is answered, whichever ask has the number now.
    suspend fun decide(id: Int, allow: Boolean, session: Boolean = false, at: Long = 0L) =
        post("/api/phone", json("action" to (if (allow) "allow" else "deny"), "id" to id,
                                "session" to (allow && session), "at" to (if (at > 0L) at else null)))
    suspend fun phoneUntrust(node: String, project: String, askerUid: String) =
        post("/api/phone", json("action" to "untrust", "node" to node, "project" to project, "asker_uid" to askerUid))
    suspend fun pending(project: String) = get("/api/pending?project=${enc(project)}")
    suspend fun pendingAct(project: String, allow: Boolean, ids: List<String>) =
        post("/api/pending", json("project" to project, "action" to (if (allow) "approve" else "deny"),
                                  "ids" to JSONArray(ids)))
    suspend fun roadmap(project: String) = get("/api/roadmap?project=${enc(project)}")
    suspend fun roadmapAdd(project: String, text: String) =
        post("/api/roadmap", json("project" to project, "action" to "add", "text" to text))
    suspend fun roadmapShelve(project: String, id: Any) =
        post("/api/roadmap", json("project" to project, "action" to "shelve", "id" to id))
    suspend fun roadmapRemove(project: String, id: Any, why: String) =
        post("/api/roadmap", json("project" to project, "action" to "remove", "id" to id, "why" to why))
    // A step, into the session's own input. `step` null means the next one
    // that has not gone, which is what the panel sends and what somebody on a
    // phone means by "send the next bit". The answer says whether the line
    // actually landed: a step is marked sent only when it did.
    suspend fun roadmapSend(project: String, id: Any, step: Int?, note: String) =
        post("/api/roadmap", json("project" to project, "action" to "send", "id" to id,
                               "step" to step, "note" to note))
    suspend fun bugs(project: String) = get("/api/bugs?project=${enc(project)}")
    suspend fun bugAdd(project: String, title: String, severity: String, area: String, repro: String) =
        post("/api/bugs", json("project" to project, "action" to "add", "title" to title,
                               "severity" to severity, "area" to area, "repro" to repro))
    suspend fun bugStatus(project: String, id: Any, status: String, note: String) =
        post("/api/bugs", json("project" to project, "action" to "status", "id" to id,
                               "status" to status, "note" to note))
    // The number and an instruction to read it, never the report itself: the
    // tracker is the copy that stays current, and a paste starts going stale
    // the moment somebody adds a note to it.
    suspend fun bugSend(project: String, id: Any, note: String) =
        post("/api/bugs", json("project" to project, "action" to "send", "id" to id, "note" to note))
    suspend fun rules(project: String) = get("/api/rules?project=${enc(project)}")
    suspend fun memory(project: String) = get("/api/memory?project=${enc(project)}")
    // The notebook's wiki: its pages, and one page's Markdown.
    suspend fun wiki(project: String) = get("/api/wiki?project=${enc(project)}")
    suspend fun wikiPage(project: String, page: String) = get("/api/wiki?project=${enc(project)}&page=${enc(page)}")
    suspend fun artifacts(project: String) = get("/api/artifacts?project=${enc(project)}")
    suspend fun git(project: String) = get("/api/git?project=${enc(project)}&what=status")
    suspend fun nodes() = get("/api/v1/nodes")
    suspend fun nodeAct(id: String, action: String) =
        post("/api/v1/nodes", json("action" to action, "id" to id))
    // A node's toolchain store, and what may be added to it. The listing is
    // NOT administrators-only: what a node carries decides whether a build
    // can run there, and that is everybody's question; installing is
    // theirs. Always a node's: toolchains are installed on nodes, and the
    // controller is never offered, here or on the dashboard's Tools tab.
    suspend fun toolchains(node: String) = get("/api/toolchains?node=${enc(node)}")
    suspend fun toolchainAct(node: String, action: String, names: List<String>) =
        post("/api/toolchains", json("action" to action, "node" to node,
                                     "names" to JSONArray(names)))
    suspend fun users() = get("/api/users")
    /** One account, in one Save, using the same verb the dashboard's modal uses, so
     *  the owner protections that live in users.py hold here too. A blank
     *  password leaves the existing one alone. */
    suspend fun userEdit(name: String, role: String, projects: List<String>, password: String) =
        post("/api/users", json("action" to "edit", "name" to name, "role" to role,
                                "projects" to JSONArray(projects), "password" to password))
    suspend fun userAdd(name: String, password: String, role: String) =
        post("/api/users", json("action" to "add", "name" to name,
                                "password" to password, "role" to role))
    suspend fun userRemove(name: String) =
        post("/api/users", json("action" to "remove", "name" to name))
    suspend fun profile() = get("/api/profile")
    suspend fun profileSave(fields: Map<String, String>) =
        post("/api/profile", json("action" to "save", "profile" to JSONObject(fields)))
    suspend fun password(current: String, next: String) =
        post("/api/profile", json("action" to "password", "current" to current, "password" to next))
    suspend fun prefs(project: String, patch: Map<String, Any>) =
        post("/api/prefs", JSONObject(patch).put("project", project))

    // ---- what the dashboard grew in September, as the app reads it ---------
    // The notebook's Design view: the themes, the rules and the pages.
    suspend fun design(project: String) = get("/api/design?project=${enc(project)}")
    // The account's own conversations with Claude on a project, and one of
    // them as the text the Profile tab downloads, stamped in this device's
    // zone. The text is a download like the APK: megabytes, into a file.
    suspend fun transcripts(project: String) = get("/api/transcripts?project=${enc(project)}")
    fun transcriptPath(project: String, id: String) =
        "/api/transcript?project=${enc(project)}&id=${enc(id)}&tz=${enc(java.util.TimeZone.getDefault().id)}"
    // The version, and where a bump would land.
    suspend fun version(project: String) = get("/api/version?project=${enc(project)}")
    // AerieOS's own changelog, as the welcome panel shows it.
    suspend fun welcome() = get("/api/welcome")
    // A project's containers, on its own node, and the three verbs a person
    // presses on one: they run as jobs, and the row says what became of them.
    suspend fun docker(project: String) = get("/api/docker?project=${enc(project)}")
    suspend fun devapp(project: String, instance: String, action: String) =
        post("/api/devapp", json("project" to project, "instance" to instance, "action" to action))
    suspend fun tests(project: String) = get("/api/tests?project=${enc(project)}")
    suspend fun jobs() = get("/api/v1/jobs")
    // A message into the account's own session: the one thing a
    // phone cannot do without a terminal, and the server narrows it to the
    // caller's own conversation, control characters stripped.
    suspend fun say(session: String, node: String, text: String) =
        post("/api/say", json("session" to session, "node" to node, "text" to text))
    // The Git view's network verbs: fetch, pull (fast-forward only), push.
    suspend fun gitAct(project: String, action: String) =
        post("/api/git", json("project" to project, "action" to action))

    // ---- 0.7.0: the coding agents, and a project's archive and lock --------
    // A session of the account's own ended, any agent's: the chooser's End
    // (the page's endSession). `node` is the node it runs on, by id.
    suspend fun endSession(session: String, node: String) =
        post("/api/session", json("action" to "kill", "session" to session, "node" to node))
    // The slot a session about to start takes (the page's launchFree): the
    // controller's pick, the lowest free for this account, so a start here
    // and one in a browser a moment apart get two sessions and not one
    // between them. `conv` is the conversation it goes on with, or "". 0
    // from a controller that has no such ask yet (its 404): the caller then
    // names the slot itself, as every start did before. A refusal (every
    // slot taken, a conversation running elsewhere) is the controller's
    // sentence, thrown.
    suspend fun agentSlot(project: String, agent: String, conv: String = ""): Int = try {
        post("/api/agent/slot", json("project" to project, "agent" to agent, "conv" to conv)).optInt("slot", 0)
    } catch (e: ApiError) { if (e.status == 404) 0 else throw e }
    // Out of sight and nothing else, its owner's or an administrator's.
    suspend fun archive(project: String, on: Boolean) =
        post("/api/archive", json("name" to project, "archived" to on))
    // Holds people out, and ends the sessions it holds out; the answer names them.
    suspend fun lock(project: String, on: Boolean) =
        post("/api/lock", json("name" to project, "locked" to on))
    // The coding agents on one node (the Agents page): each one's version
    // against the latest, and Install, Update or Remove on one.
    suspend fun agents(node: String) = get("/api/agents?node=${enc(node)}")
    suspend fun agentAct(node: String, agent: String, action: String) =
        post("/api/agents", json("node" to node, "agent" to agent, "action" to action))
    // A new project's brief, waiting for its first session: read, then
    // staged as that session's first prompt or set aside.
    suspend fun brief(project: String) = get("/api/brief?project=${enc(project)}")
    suspend fun briefAct(project: String, action: String, text: String = "") =
        post("/api/brief", json("project" to project, "action" to action, "text" to text))

    /** The dashboard's own sign-in, for the one screen that is the
     *  dashboard's page rather than its API: a session's terminal, which
     *  is a page and a WebSocket a WebView opens. Basic auth is not asked
     *  for there (an unsigned request is sent to /login), so the WebView
     *  carries the cookie a browser would get, from the same /login the VS
     *  Code extension signs in through. The cookie's value, or an error. */
    suspend fun webCookie(ua: String): String = withContext(Dispatchers.IO) {
        // From the phone's token where it holds one: the cookie made
        // for the WebView's own User-Agent, the browser that carries it.
        if (token.isNotBlank()) {
            val cookie = postNow("/api/v1/device/web", JSONObject().put("ua", ua)).optString("cookie")
            if (cookie.isBlank()) throw ApiError(0, "the dashboard made no sign-in for the terminal")
            return@withContext cookie
        }
        val c = URL(base.trimEnd('/') + "/login").openConnection() as HttpURLConnection
        if (c is HttpsURLConnection) Pins.hold(c, pin)
        c.requestMethod = "POST"
        c.connectTimeout = 15_000
        c.readTimeout = 30_000
        c.instanceFollowRedirects = false
        c.doOutput = true
        c.setRequestProperty("Content-Type", "application/x-www-form-urlencoded")
        c.setRequestProperty("User-Agent", "AerieOS-app/${BuildConfig.VERSION_NAME} api/${BuildConfig.TARGET_API}")
        try {
            val form = "username=${enc(user)}&password=${enc(password)}&next=%2F"
            c.outputStream.use { it.write(form.toByteArray()) }
            val status = c.responseCode
            val cookie = (c.headerFields["Set-Cookie"] ?: c.headerFields["set-cookie"] ?: emptyList())
                .firstNotNullOfOrNull { Regex("bb_session=([^;]+)").find(it)?.groupValues?.get(1) }
            if (status != 303 || cookie.isNullOrBlank())
                throw ApiError(status, if (status == 200) "the dashboard did not take this account's sign-in for its terminal"
                                       else "the terminal's sign-in was refused (HTTP $status)")
            cookie
        } finally { c.disconnect() }
    }
    /** AerieOS's own terminal on a page of its own: xterm.js on
     *  the dashboard's /termws, the same terminal its dock opens. */
    fun termUrl(arg: String) = base.trimEnd('/') + "/terminal?arg=" + enc(arg)

    /** An artifact's BYTES, into a file. The only call here that is not JSON:
     *  the newer APK is an artifact like any other, and installing it from the
     *  phone is the difference between an app that can update itself and one
     *  that needs a desktop to reach the same file. Streamed rather than read
     *  into memory: this is twelve megabytes. */
    suspend fun download(path: String, dest: java.io.File): java.io.File = withContext(Dispatchers.IO) {
        val c = open(path, "GET")
        c.setRequestProperty("Accept", "*/*")
        try {
            if (c.responseCode >= 400) {
                val said = c.errorStream?.bufferedReader()?.use { it.readText() } ?: ""
                throw ApiError(c.responseCode,
                    try { JSONObject(said).optString("error") } catch (e: Exception) { "" }
                        .ifBlank { "HTTP ${c.responseCode}" })
            }
            dest.outputStream().use { out -> c.inputStream.use { it.copyTo(out) } }
            dest
        } finally { c.disconnect() }
    }

    /** Where the companion APK is served from, given the bare filename
     *  /api/meta reports. AerieOS's own dist/, which is the one project
     *  that builds this app. */
    fun apkPath(apk: String) =
        "/api/artifact?project=AerieOS&path=" + enc("dist/$apk")

    companion object {
        /** Trade the person's name and password (and code, where the
         *  account has a second factor) for this phone's own token, over a
         *  connection held to `pin`. The password goes nowhere else. */
        suspend fun signIn(base: String, user: String, password: String, device: String, code: String, pin: String): SignedIn =
            withContext(Dispatchers.IO) {
                val api = Api(base, "", "", "", pin)
                val j = api.postNow("/api/v1/device/signin", JSONObject().put("username", user).put("password", password)
                    .put("name", device).put("kind", "phone").apply { if (code.isNotBlank()) put("code", code.trim()) })
                val tok = j.optString("token")
                if (tok.isBlank()) throw ApiError(0, "the dashboard answered no token")
                SignedIn(tok, j.optString("account"))
            }

        fun enc(s: String) = java.net.URLEncoder.encode(s, "UTF-8")
        fun json(vararg pairs: Pair<String, Any?>): JSONObject {
            val o = JSONObject()
            for ((k, v) in pairs) o.put(k, v ?: JSONObject.NULL)
            return o
        }
    }
}

/** The status's agents as the app's table: each row's id, names, models
 *  and efforts, the keys its kept pick is under (`kept`), and whether a pick
 *  rides its terminal's argument (not an agent whose pick is the space's own).
 *  None for a controller with no coding agent, null for a status that
 *  carries no table. */
fun agentRows(status: JSONObject?): List<Agent>? =
    status?.optJSONObject("agents_table")?.takeIf { it.has("agents") }?.arr("agents")?.filter { it.str("id").isNotBlank() }?.map { r ->
        val kept = r.strs("kept")
        Agent(r.str("id"), r.str("name", r.str("id")), r.str("product"), r.strs("models"), r.strs("efforts"),
              modelKey = kept.getOrNull(0) ?: "${r.str("id")}_model", effortKey = kept.getOrNull(1) ?: "${r.str("id")}_effort",
              rides = r.str("model_from", "list") != "space", signsIn = r.bool("signin", true),
              routed = r.str("model_from") == "router")
    }

/** The models a project's model router offers its sessions, by their ids;
 *  none where no router allows the project (the row's `router` is null). */
fun routerModels(project: JSONObject?): List<String> =
    project?.obj("router")?.arr("models")?.map { it.str("id") }?.filter { it.isNotBlank() } ?: emptyList()

// JSON helpers: every field read with a default, because the dashboard
// moves and a missing key is a blank on screen, never a crash.
// JSON null is a blank, not the word "null": optString renders a null value
// as the string, which is how a project with no branch read "null" on the
// projects list.
fun JSONObject.str(key: String, default: String = "") = if (isNull(key)) default else (optString(key, default) ?: default)
fun JSONObject.int(key: String, default: Int = 0) = optInt(key, default)
fun JSONObject.bool(key: String, default: Boolean = false) = optBoolean(key, default)
fun JSONObject.obj(key: String): JSONObject = optJSONObject(key) ?: JSONObject()
fun JSONObject.arr(key: String): List<JSONObject> {
    val a = optJSONArray(key) ?: return emptyList()
    return (0 until a.length()).mapNotNull { a.optJSONObject(it) }
}
fun JSONObject.strs(key: String): List<String> {
    val a = optJSONArray(key) ?: return emptyList()
    return (0 until a.length()).map { a.optString(it) }
}
