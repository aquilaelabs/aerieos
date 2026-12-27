# The companion app

The companion app is AerieOS on an Android phone: the spaces and their
notebooks, the approvals and the notifications, without the terminals.
Download it from its card on the **Library**, under Build on the rail, in the For you section. This doc covers what it
does, pairing it with several AerieOS controllers, its lock, Claude from the phone,
its notifications, and how it is kept in step with the dashboard and built.

`apps/android/` is an Android app that does most of what the dashboard does,
minus the terminals: the spaces and their notebooks (roadmap, bugs,
briefing, wiki, design, artifacts, containers, tests, the repository's state),
the approvals, the nodes, the jobs, the accounts and your profile, in the
shape an Android app takes, screens and a bottom bar. Sign in with the dashboard's address and your account,
and your authenticator's code where the account has a second factor: the
password is traded once for the phone's own token and kept nowhere, the
token sits in the device's encrypted preferences, and Profile lists the
phone under your devices, where Sign out ends it. At an https address the
app keeps what it met at sign-in, the authorities' word for the name or
else the dashboard's own key (the one its console prints at every start),
and refuses another key after; the terminal's page is held to the same key.
A phone signed in before this trades its kept password for a token at its
next start.

**More than one AerieOS.** The app pairs with as many dashboards as
you have: **Add another** under More signs in to the next, with a
name for it (home, work), and the one in front is picked from Home's title
or the list under More. Every pairing is watched, and each note names the
dashboard it came from once there are two, so an ask from one is never
answered on the other. **Forget**
takes a pairing off, with what the watch remembered about it.

**A dashboard with its own certificate.** Where no authority vouches for an
address (the install's own certificate, on a LAN), the app shows the
certificate's key before your password is sent and asks whether it matches:
the dashboard shows the same one on your Profile page, under **Signed in as
you**. Every later connection is held to that key. A sign-in that meets
another one says that it changed and asks again: a certificate that was made
again keeps its key, so another key is a new install or somebody in between.

**Its lock.** **Lock the app when it opens**, under More, asks for the
phone's own lock, a fingerprint, a face or its PIN, every time the app
comes to the front. Nothing of the app's own is stored for it, and
a phone with no screen lock set is told to set one first.

**The coding agents, from the phone.** A space opens on its Agent view,
the dashboard's **Manage agent** chooser in a phone's shape: for
the node the space runs on (a picker where it runs on several), a row for
each agent installed there, Claude, ChatGPT (Codex CLI) and Copilot, with
how you stand on it. A session of yours that is running says whether it is
working or waiting on you and offers **Open**, **Restart** (which resumes
the conversation it is in) and **End**; a second one of the same agent has
a row of its own, **Claude 2**. An agent whose first session is not running
offers **Resume** for its last conversation and **New**, which turn to the model
and effort it starts on; a new space's first session goes through its
brief first. A node you have not signed in to that agent on says so: a
sign-in is each node's own, made on the dashboard's Installed page. Open and
Start are the session's terminal, the dashboard's own terminal page
(`/terminal`) opened in the app; closing it leaves the session running. Above the rows, each session
of yours has a box to say something to it, which goes into that session's
input and nowhere else (`/api/say`). Under them are your conversations on
the space, named for their agent: **Read the end** shows what was said
last, and **Share** hands the whole text to another app. The spaces list
says the same per space, so the question a phone is picked up to ask, *is
it done?*, is answered before anything is opened; an archived space
folds away under **Archived** at its foot, and a locked one carries its
lock. A space's **⋯** has Archive and Lock where your roles give them.

**What else a space's views do.** Design is read here: the pages as
their boards, the themes with their colors, and the rules under what they
hold for. Docker lists the space's containers with Start, Stop and
Rebuild, each asked twice and run as a job on its node. Artifacts names
the version and opens a file of `dist/` with whatever the phone has for
its kind, which for an APK is the installer. Git fetches, pulls
(fast-forward only) and pushes under the space's push rights. Settings
sets each agent's model and effort (yours, on this space) and the
space's color, staged until Save. Tools lists a node's toolchains and,
under Coding agents, Claude Code, Codex CLI and Copilot CLI with Install,
Update and Remove.
The controller's own settings are not in the app.

**Its look.** The app wears the dashboard's schemes, by the same names and
hexes, chosen under More and kept on the device.

**Notifications.** The app asks the dashboard what the bell would show and
posts it: on the interval you set while the app is open, and about once a
minute in the background through an inexact alarm, so nothing stays in the
shade between questions and the icon carries no dot of its own. A session
asking for your phone or for root on a node arrives as a notification with
**Approve** and **Deny** on it, answered without opening the app; changes a
session has waiting, a session of your own coming free to take a message
(a switch under More turns that one off), and a node whose agent is
behind or out of window or whose coding agents are behind, and whatever
else the bell lists for a node (short of room, a release that cannot be
signed), arrive as notes
that open the right screen, on the dashboard they came from. The note that a session is waiting on you
is one for each session, names the space and the session first (**Claude 2**
for a second one) and follows the space's *During a test run*
setting: where a new ask interrupts a run, it comes as soon as the session
is waiting, tests running or not, and says so; where a new ask waits for
the run, the note waits too, and comes when the tests finish. `aerie test`
tells the dashboard when a run starts and ends, which is how it knows;
a run that never reports its end is forgotten after four hours. A
phone left alone can hold the alarm back for some minutes, which is why the
dashboard's bell carries the same questions. There is no push service: the phone reaches
your AerieOS directly, on your network or over your tailnet, so nothing
needs an account with anybody, and nothing is kept in the repository.

**Keeping it in step with the dashboard.** `apps/android/api-surface.json` names
every path the app calls and the fields it reads, and carries a number that
`server.py`'s `APP_API` and the app's `TARGET_API` both carry. The dashboard
suite's `appapi.mjs` holds the running server to that file, each field's
type pinned too, so a change that removes, renames or retypes a field or a
path the app reads fails the suite; and the app compares the dashboard's
number to its own on the More screen and says when either is behind, naming
the newer APK in AerieOS's own Artifacts view. A field may be added at any
time; one is removed only in the release after the app stopped reading it,
with the file, the constant and a changelog line moved in that change. The
controller says the oldest app it still answers too (`APP_API_MIN`): an app
from before that is told, in the one sentence every screen of it shows, to
update from its card on the Library, and `aerie lint` holds the file to the
copy the newest release carried, so nothing a released app reads leaves
between releases unsaid.

**Building it.** `.github/workflows/android-app.yml` builds the unsigned
release APK on a node's runner: the JDK and the Android SDK come from the
node's toolchain store, the same environment every `aerie` job gets, on a push
to `main` that touches `apps/android/`, names it by `aerie version --file`, drops it
into AerieOS's `dist/` where the runner's machine mounts the spaces
share. A tag's own run builds it on a hosted runner instead, and so does a
release rehearsal (the workflow's `hosted` input), so the first tag is not
the first hosted build. For a release it is handed to the controller as the artifact
`bb-release-apk-TAG`, which the controller has signed on AerieOS's node
with its own sideload key and attaches to the release (docs/building.md, "A
release's APK is signed on the space's node"); no key or password is a
GitHub secret.
Nothing else is kept as a workflow artifact: one artifact per push filled
the account's Actions storage in a month. Every file the build
resolves is held to its sha256 by `gradle/verification-metadata.xml`, and
Gradle refuses one that is not those bytes; a change that adds or moves a
dependency writes the file again, from a clean Gradle home so every file
a hosted runner fetches is in it: `./gradlew --write-verification-metadata
sha256 --refresh-dependencies help assembleRelease assembleDebug` in
`apps/android`, with `GRADLE_USER_HOME` pointed at an empty folder. Locally, `cd android && ./gradlew
assembleDebug` with `JAVA_HOME` and `ANDROID_HOME` pointed at a node's store.
On a node the build writes under the node's own disk rather than the
spaces share (a job's cache folder, or the account's folder in AerieOS's cache under `~/.cache`),
because a directory emptied and removed in one build on NFS can fail to go
; `./gradlew bbApk -PbbOut=NAME.apk` puts the debug APK into `dist/`
from wherever it was built, and that is what `aerie build` runs.
