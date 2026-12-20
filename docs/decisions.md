# Design decisions

Why it is this way: each paragraph here was lifted out of the section of [how-it-works.md](how-it-works.md) it is headed with, and keeps its dates, bug numbers and reasons.

## The toolchain store lives outside the image

The reason is arithmetic. `/opt` is discarded and rebuilt on every image
update, and the update is weekly, so a toolchain baked into the image is
re-downloaded forever: the Android emulator alone is 800MB, a system image
about 2GB. On the share they are downloaded once and the update walks past
them. Map no share and everything falls back to the home volume, which also
persists, but mixes 30GB of system images in with your shell history.

**A row says what it is doing, and not how far along it is.** `installing`
with a ticking ellipsis for the whole of an install, `removing` for a removal.
There was a percentage and a bar here, scraped from whatever each recipe
printed, and it was retired: every one of them meters differently and several
mislead by accident. sdkmanager counts a single fraction across a whole
operation, changes the label part way through, and parks it in the fifties for
the minutes it spends writing a system image. `playwright install` fetches five
bundles and meters each from zero. rustup prints no percentages at all down a
pipe. A row relaying any of that faithfully still read as a bar that had
broken, so the honest answer is the one that does not pretend to a
denominator. The full output of every job goes to the log under the buttons,
which is where to look when "it is working" is not enough.

Whether a newer one exists is a network round trip to a different upstream per
toolchain, so that one is a slow background errand rather than something the
poll does: **once a week**, counted from when a check last actually happened
rather than from when the container came up. A restart used to mean a full
round of upstream requests three minutes later, so an afternoon of image
updates was an afternoon of asking the internet for answers that had not
moved. **Check for updates** asks on demand, which is what somebody presses
when they want to know now, and editing the catalog forces one: the stored
answers describe recipes, and a changed recipe has no answer yet.

Either way the answers are what the rows show. A check answers for the rows
that are *not* installed too: the version there is what Install would fetch,
plainly rather than in amber, since nothing about it is news. What a check
found is kept on the state volume and dated on the page.

**Update checking is a question, not a background service.** Each answer costs
a network round trip to a different upstream: the Flutter branch head, the
.NET installer's own dry run, Swift's release redirect, the browser revisions
Playwright's module wants, sdkmanager's update table, so nothing is checked
until `bb toolchains check` or the tab's **Check for updates** asks. An unchecked
row says nothing rather than implying it is current. Updates then run through
each toolchain's own mechanism rather than a delete-and-reinstall: Flutter
moves to the branch head, .NET installs the current LTS beside what is there,
sdkmanager updates its packages, and Swift and the browsers fetch the version
they now want.

**Moving the share later is a host-side job.** The container knows one
location (whatever `/sdk` is mapped to), so relocating that directory on the
server and re-pointing the mapping is invisible from inside: stop the
container, move the folder, start it again. There is deliberately no command
for it. (Toolchains left on the home volume from an older image keep working
where they are: the startup wiring points at whichever location actually
holds them, and says so.)

**What stays in the image, and why.** Anything apt installs (the JDK,
ffmpeg, imagemagick, build-essential) integrates with the system and cannot
live on a share. So do the small CLI tools `bb lint` promises: shellcheck,
hadolint, actionlint, and the Android bootstrap, `sdkmanager` and `adb`,
which is what installs everything else. Playwright's *module* and its system
libraries stay; only the browser bundles move. The Actions runner is not in
the image at all any more: every runner lives on a node, installed from the
Nodes tab, so the controller carries neither the runner nor the toolchains a
job needs.

## Multiple Android versions

**That server is watched, three times over.** It has died hours into a boot
with nothing in its log: no error, no signal, a clean startup and then
silence, and what made that expensive was the silence rather than the death:
the emulator went on working, on software, and every timing conclusion drawn
afterwards was wrong. So it is restarted up to three times with a backoff
and then **stopped, and said**. An unbounded respawn against a card the host
has taken back would be worse than the silence it replaces, so the card is
checked before each attempt: if `nvidia-smi` stops answering, the watch ends
there and records that instead. Either way `bb emu gpu` and `bb doctor` print
what happened, which is what turns a silent drop to software into a stated one.

## The notebook

It exists because nothing else on this box can hold that. `gh` is
unauthenticated here on purpose, so GitHub Issues are unreachable from inside
the container, and until this, something noticed mid-task and left undone
lived in the conversation and died with it.

That is deliberately the opposite of the panel's rule, where unsaved work is
per-tab and cannot cross. The two models are answering different questions. In
the panel the thing being edited is on screen and Save is the commit, so each
tab holds its own; for a session the file is the only way anyone can see what
it is doing, so the work lands as it happens and only the *record* waits.

**Edits are written immediately, and a running session is told by itself.** A
phone that dies half way through tidying a list must not lose it, so the write
does not wait for anything. The telling used to: every telling types a line
into the session's input box, which spends a turn and lands mid-task, so it
had to be a button somebody remembered to press.

It is not a button any more. The `UserPromptSubmit` hook every session runs
under carries the news back for free: a hook's stdout is added to the turn as
context, so the next prompt the session is given arrives with one line saying
what moved. Nothing is spent and nothing is interrupted. The watermark is **per
session**, so two people sharing a project each hear once, and neither clears
it for the other; a session's first prompt is silent, because it was handed the
whole list in its system prompt a moment earlier.

Which leaves **one Save**, where there were two. The second typed the line
into a running session's input box, and it existed because that was the only
way anything reached one; with the session told by itself, what it bought was
the difference between telling somebody now and telling them when they next
look up, not a difference worth a permanent control, when the session's own
tab is one tap away. Save writes any memory edits, replays whatever the list
has staged, settles the panel, and says nothing. It is dead until something
has moved.

The line **names which half moved** (the roadmap, the memories, or both),
because "something changed" sends somebody to look at both, and one of the two
is a directory of files. The same line still rides on a **sent step**, which
is a message going to that session anyway: there it costs nothing extra, which
is the one place it never did.

A launch flag rather than a `/model` typed ahead of each message, for two
reasons: claude puts a confirmation behind that command, and a dialog is
exactly what "the pane has stopped changing" looks like, and it saves the
switch as the default for *new* sessions, so a per-project pick would leak to
every project.

**Unsaved work does not follow you between the four tabs.** Leaving one asks,
and answering yes throws the change away rather than carrying it along. It used
to carry: an edit left on Memory sat in a variable no tab switch touched, so
you could meet it again much later with no memory of making it, and Save from
another tab would write it. The tab close asks the same question for the same
reason.

What goes over is **a number and an instruction, never a copy of the report**.
The line asks the session to run `bb bug show N` for the area, the repro,
expected against actual and the notes so far, and tells it to close the bug
with `bb bug fix N "what fixed it"` when it is done. That is deliberate: the
tracker is the copy that stays current, and a report pasted into a
conversation starts going stale the moment anybody adds a note to it: the
session would then be working from the paste while everything else here reads
the file. One number cannot drift. It also means a bug that has grown a long
analysis costs the same to hand over as a one-line report.

The list lives in `/config/roadmap.json`, beside the tab strip and the locked
projects: deliberately **not** in the repository. A list like this churns far
faster than commits, and a checkbox tapped on a phone should not turn into an
uncommitted change. Anything that deserves to be permanent graduates out of it:
into `CLAUDE.md`, a commit message, or a test that fails when it regresses.
Thirty open items is the ceiling, because the list is read at the start of
every conversation and one nobody can take in at a glance is one nobody reads.
Ticked items stay a week, then go.

## The dev instance and the Docker manager

The boundary is the machine: a VM holding nothing anybody minds losing. What
the code adds bounds the **shape** of what gets sent rather than what it may
reach: every docker call goes through one function, which refuses any argv
that is not a `compose` call carrying a `--project-name`, two reads (`version`
and `ps`), or one of the three one-shot commands that tend the dev-data
directory, recognized by rebuilding the exact argv rather than by allowing the
verb. So a bug in a caller cannot become a freeform docker call. The **compose file** is the other half, and the one no
check on a NAME can bound: a file that says `privileged: true` and mounts `/`
produces a container named as innocently as any other. So it is read before anything
starts, and `privileged`, host `pid`/`network_mode`, and bind mounts landing
outside the project and `${AERIE_DEV_DATA}` are named on the row and put in a
confirmation. Confirmed once per set rather than per press: an
acknowledgement given every time is one nobody reads, and asked again the
moment the file reaches for something new. It warns rather than refuses: a
legitimate compose may genuinely want a host path, and nothing here can tell
which. That confirmation is a person's own press of Build. A session's build
is not asked it (26 Sep): the project's **Run its container** setting answers
for a session there as it does for every other container, so `auto` builds,
`ask` puts the build in front of a person, whose Allow is the confirmation,
and `deny` refuses. A session on `auto` that stopped here anyway was a
setting saying yes and a gate saying no to the same build.

**What a container is called** is what you called it: `radarr`, not
`bbdev-myproject-radarr`. The daemon is a machine with nothing else on it, so
there is nothing to keep a container out of the way of, and a name that is
three words of ceremony in front of the one you typed is only harder to find in
`docker ps`.

It was a button for one release, and that was a mistake worth naming: a
control you have to press before another control is not a step, it is a trap.
Nothing about it was ever a decision.

**There is no primary docker manager** (25 Sep). For a while the newest
enrolled node that ran docker was "the default node": the Docker tab opened
on it, the doctor called its daemon "the docker daemon", and a project with
no node sent its container there. With two nodes that meant every new
project landed on the machine enrolled last, which was never the one the
operator meant. Now a project's containers go to the project's node and
nowhere else: a project with no node has no daemon, Send to Docker and New
container make the person pick one and say why, `bb devapp` says the project
has no node, and New project offers a node rather than none. The one place a
pick still has to come from nowhere is the Docker tab's first open, and that
is derived from where the projects are bound (the node most of them use)
rather than from enrolment order. Doctor reports each node's daemon on its
own line.

## A new project's brief is the first session's, not CLAUDE.md

What New project was told to build used to become the project's CLAUDE.md,
and Claude Code reads CLAUDE.md at the start of every session as standing
instructions that override its defaults. So a request written on the first
day (a stack, a layout, three tabs) went on asserting itself after the
project had moved past it, and nothing kept it current (the operator, 28
Sep). A request is a task for one session. It is kept as
AERIEOS-BRIEF.md, a name Claude Code does not load, out of git; the first
Claude press shows it in a dialog to change, with the model and effort, since
nothing has started; the session takes it as its first prompt, and it leaves
the tree then, kept outside the codebase rather than deleted. CLAUDE.md is
left for the project to write about what it is.

## Captures go by age, never by need

A reel's sheet and an emulator shot land in the project's `dist/`, because
the Artifacts tab is where a person looks for what a session produced, and
nothing can tell when one is done with: two sessions on one project may each
be reading a reel the other made, and a session ending is not evidence that
its reel is. So they are removed by age (the project's "captures kept" days,
7 by default, swept on the read that draws the tab) or by somebody's hand
(Remove on the fold, `bb capture prune NAME` from a session), never by a
guess about need, and only the sheet and the record go to the share: the
recording and the full-size frames stay on the node's own disk (27 Sep).

## Analysis

**The subtraction alone stopped being enough when `/workspace` stopped being
the whole share.** Pointing it at the projects folder: a better arrangement,
and the one that cut most of this noise; put the toolchain store *outside* the
directory being subtracted from, and 267 trivy findings about vendored
Flutter, Go and Android toolchains went straight to "unattributed": improving
the layout regressed the classifier. So the wider question is asked as well.
`/proc/self/mountinfo` says what this container mounts from beside its own
projects folder,

```
/development/projects -> /workspace
/development/SDK      -> /sdk
```

so `SDK` is known to be a share rather than a project, wherever the shares
are moved to next, and still without a list of what to skip. A name that is a
valid project is never taken this way, whatever it is mounted from: an
appdata directory called `Aerie-Workshop` would otherwise teach it to ignore
an Aerie-Workshop space's own findings, which is the one mistake here that hides
real work instead of noise.

**A report a whole cycle behind its siblings is not counted**, and the
Analysis tab's footer says which and by how much. A scanner that dies leaves its *previous* report in
place: a host script worth having does not overwrite a good report with
nothing, so a dead scanner and a live one are the same file to everything
downstream. On 28 Aug a trivy that had been crashing for four days was still
supplying most of this box's findings, against a directory layout that had been
changed in between: the scanner's volume was fixed, the numbers did not move,
and the fix looked broken. `bb findings` leaves the same file out and says so,
and reads it anyway if you name it on the command line.

A day is the line, and the size is the argument. One scan run writes every
report within minutes of itself, so anything measured in hours is the same run.
Re-running *one* scanner by hand, the obvious thing to do after fixing
one, must not blank its siblings. A report left behind by a failed scanner is
behind by a whole cycle, which for any cadence anybody runs is more than a day.

## A phone, and asking before touching it

That is a door that is shut by default rather than a wall. A session on the
node could set `ANDROID_ADB_SERVER_PORT` itself and go straight there;
nothing on one machine can be a wall. What it buys is that reaching the phone
is a deliberate act rather than an incidental one, and that every deliberate
one leaves a question on the owner's screen.

**A phone is the person's who connected it** (4 Oct). Only they lend
it to a project, from the project's row, and nobody else may, an
administrator included: whose phone a session drives is not a role's to
decide. A session never connects, lends or disconnects one. Lent, each
command a session runs on it still asks its owner, in their bell alone,
because a project's settings are everybody's on the project and whether a
session drives somebody's phone is theirs to say each time. An
administrator may disconnect it, since a connected, lent phone is a
machine-wide fact somebody has to be able to end; nobody connects over it.

**Allow for this session** (the operator, 4 Oct). Answering every command
was too much, so the owner has a second answer: this one and the rest from
that account's sessions in that project, to that phone, run without asking
for as long as it is lent there (an hour where it is not), until they take
it back on the Phone tab or the companion app, take the phone back or
disconnect it. A session token names its project and account and nothing
finer, so "this session" is that account's sessions in that project. Each
command so allowed is still an ask on the record, answered at once in the
owner's name, and the companion app keeps a note in the shade for as long
as a grant, or a lend, lasts; tapping it ends it.

**An ask reaches the app in a second, by a held request** (4 Oct).
The app asked on Android's alarm, which an idle phone stretches to nine
minutes or more against a fifteen-minute window to answer. A switch in the
app (Hear asks at once) runs a foreground service holding GET
/api/phone/wait open; the dashboard answers it the moment this account's
phone asks, lease or grants change, or after 45 s, and the app runs its
usual round. No Firebase: every install would need its own project and
keys, and the phone already reaches its AerieOS directly. Android still
cuts a sleeping phone's network unless the app is exempt from battery
optimisation, so the switch offers that too.

## How a view knows to re-read

Requests wait **fifteen minutes**, not five, and the card counts down. Five
assumed somebody was already watching the dashboard; a request that expires
before it is ever seen is worse than one that waits, because the session is
idle either way and only one of the two ends in an answer.

## Reading CI from inside the container

Two details that are load-bearing. The job sets `shell: bash` rather than
taking the default `bash -e`, because the difference is `pipefail`, without it
the tee's exit status becomes the step's and a failing linter reports success.
And the logs live on the node's disk rather than in a job's temp directory,
because a log that vanishes with the job is no use for *"what broke while I
was away?"*.

## Catching up after time away

It is deliberately a pull and not a ritual. A session's prompt already carries
the roadmap and the open bugs, paid for on every conversation in the project;
most conversations never ask about last week. Reach for it when the first
message refers to history (*"it finally built"*, *"is that still broken?"*),
which is exactly when the alternative is four or five commands.

## Push rights

**What decides which branches can be written is GitHub's, not this box's.** A
credential that can push can push to any branch, `main` included: no GitHub
credential has a per-branch scope: fine-grained PATs and classic PATs are
repository-level, and a deploy key is read or write on the whole repo. So
there is nothing to grant here that pushes to a branch and not to the default
one. If a merge should be somebody's decision rather than a push, the control
is a **ruleset on the default branch requiring a pull request**, set once per
repository on GitHub. Nothing in this container can do that for you, and a
local refusal would only be one more guardrail a shell can step around.

Projects that already existed when this arrived are granted retroactively if
their GitHub remote is an ssh one, recorded as `key`. Those are the repos that
were already being pushed to with deploy keys, and a new rule is not a reason
to take away something that worked. https remotes are not seeded: those
authenticated with a container-wide token, and one of their own is
the way back.

## The owner account

That is deliberate rather than a convenience. The alternative was a password in
the container's environment, where it is readable by anything that can read the
template, stays readable forever, and is the one credential that opens a shell
on this box. What the dashboard publishes is a writable shell inside a
container holding a loaded ssh-agent and read-write mounts of every project,
worth as much as the ssh keys are, so it is worth typing once into a form
instead.

## Accounts

**An `admin` has a shell, and a shell is everything.** Every session runs as
the same user inside the container: deliberately, so everything written to
your array keeps the ownership `PUID`/`PGID` give it, which means an
administrator can reach any account's files if they go looking. Give that role
to people you would give the server to.

**A Claude login is one account's, on one node (30 Sep 2026).** A person
signs in on each node they work on, from that node's row, and signs out
there. It was asked for as a simplification and it is one: there is no
account-wide identity to keep, no rule that a second node must be the same
Anthropic account as the first, no sign-out that has to reach machines that
are not listening, and no switch for two AerieOS accounts on one login,
because nothing refuses that any more; the Users tab says it on both rows,
since Anthropic's terms allow one person per Claude account. What is kept is
what each node reported, per account. The cost is a sign-in per node, which
a project's Claude button offers the first time it is needed.

## Telling a project's sessions about this environment

This used to be a 53KB block rendered into every project's `CLAUDE.local.md`
and pushed again whenever the template moved, with a window gate that ended
sessions when a copy fell behind. The copy was the problem: nothing kept it
current, and the machinery that policed it was larger than the thing it
policed.

A project set up before that may still carry one. Earlier still the block was
written into `CLAUDE.md` itself, between an `ENV:BEGIN` and an `ENV:END`
comment, and a project that committed it then has it in
its history and its working copy now: prose about machinery that is gone,
which nothing here reads and nothing here will ever update. It does no harm
beyond being wrong. Removing it is an ordinary edit to the project's own
`CLAUDE.md`, made and committed by whoever owns the project; AerieOS does
not offer to do it, because that was always a commit to somebody else's
repository. A leftover `CLAUDE.local.md` is the same text outside git and can
simply be deleted.

## Logs

**Start with the boot log.** It used to end when the startup hooks
finished, so anything that broke an hour later was in a different file that
nothing pointed at. The dashboard's output is now split as it is written: all
of it into `dashboard.log`, and the warnings and errors copied into the boot
log as they happen. So the session's story is in one file and the detail is
next door, including a failed compose call, which the Docker manager reports
in both places.

## Starting the emulator by hand

**`bb emu start` is the only way an emulator is started (30 Sep 2026).** A
session that started the binary by hand slept five seconds and met a cold
boot's "System UI isn't responding" dialog instead of its own app. The verb
picks the GPU this node has (hardware where the card has a display, software
otherwise, and software when the card is short of memory), waits for the boot
to finish before it returns, keeps the log where `bb emu log` reads it, and
refuses a second one. Other projects' emulators may be running on the same
node, so it first checks that the node has room for one more (its memory, and
that its processors are not saturated); without room it waits up to five
minutes and then refuses with the numbers, which is the node being full and
not a fault. An Android phone booting on the card can fill it, and
`bb emu start` then starts it again in software by itself.

## A touch with its timing kept

**`bb emu touch` and `bb phone touch` exist because adb's own input verbs
cost about 300 ms a call (by 13 Oct 2026).** That cannot time a glide across
letters or tell a long-press from a slide, so a touch is sent whole with its
timing, in screen pixels, and the line it prints says how long the stroke
took on the device. A glide moves like a hand unless `--hand ruler` says
otherwise, since a keyboard under test meets a normal hand and a stroke nobody
makes proves nothing.

## What bb tidy ends

**A server a session put in the background and left listening is ended with
the rest (by 13 Oct 2026).** A dev server or a preview holds files in the
project tree, which a later `npm ci` then cannot clear. The same sweep ends
the session's emulator through `bb emu stop`, so its state is saved, anything
else of its own on the NVIDIA card, its Gradle and Kotlin daemons and the
headless browsers a test left behind, and clears its own files from /tmp,
which in a session is memory. It touches only the session's own, never Claude
Code's folder in /tmp, and nothing a running process still has open.

## No Docker socket in a session

**A session has no Docker socket of its own (by 13 Oct 2026)** because the
daemon is the node's and its group is root there. A container is acted on
through `bb devapp`, under the project's dial, and one that does not exist yet
is an ask through `bb container new`. Such a container has no project tree
behind it: compose resolves its relative paths, `build: .` included, against
its own empty data directory, which is why one that builds from a path is
refused and this project's own code goes into Docker with `bb devapp new`.

## Gradle builds outside the project tree

**Each module's build folder is on the node's own disk, with a link at its
usual place (by 13 Oct 2026).** The project tree is copied up to the
controller as it is saved, and build output is not worth that: so AerieOS
points Gradle's build directories at the node's disk and leaves `app/build`
as a link, and its outputs are read where they always were. That holds for
builds that use the project's own Gradle home, the one `$GRADLE_USER_HOME`
names, which is also why another project's daemon never holds a lock this
build waits on; point Gradle at another home and its builds land in the tree
again.

## Ending a process by pid

**`pkill -f` is refused in a session (by 13 Oct 2026)** because a
`pkill -f PATTERN` run from a tool call matches the shell running that call,
the pattern being on its command line, and kills it. A process is ended by
its pid or with `pkill -x NAME`.

## python-ml's first import

**The first `import torch` on a node can take minutes and is not a hang (by
13 Oct 2026).** It reads gigabytes off the toolchain store; the next import
takes seconds. A session that meets it starts the job in the background
rather than waiting on it in the foreground.

## The apps a person installs

**Shipped with the controller and kept current by it, chosen on the Settings
page (19 Oct 2026).** The apps are attached to each release with their sha256, and a controller
fetches the ones it offers from the release matching its own version,
keeps each only when it matches, and serves each as a card in the Library, under Build. Which
are offered is a setting, and a seed file a compose generator writes beside
the compose file sets it before the first start, because a choice the
dashboard can make is not an environment variable (env-only-what-must).
They are not toolchains: a toolchain is what a node runs, and these run on a
person's own machines.

## Upgrades held in code

**One state version for /config, numbered migrations for the JSON stores,
a snapshot per release booted by every later build, and lint over what has
shipped (20 Oct 2026).** The operator's ask, before the first release:
keep older installs from being broken by newer versions, held where no
contributor, pull request or session can miss it, rather than in a notebook
rule that only a briefed session reads. The SQLite store already had its
numbered migrations; the JSON stores beside it had one-off migrators run at
every start (the "*" grant, the roles, the project roles, a retired
setting), each guarding itself with a flag of its own. They are migration
0001 now, run once on a /config from before the stamp, and anything later
is a new numbered file. A /config newer than the build is refused rather
than read, because a build cannot know what a later one changed; the copy
taken before every move is what a rollback restores. The copy leaves out
what grows and is rebuilt, so that keeping three is cheap enough to never
skip. The oldest state a build migrates from is a constant in
stateversion.py, 0 for 0.5.0 (every install before it), moved by the
release that drops one. Each release commits a lived-in /config made by its
own controller through its own API (tools/upgrade-snapshot.py), and the
upgrade suite starts this tree on every supported one, so a change that
loses an account or a notebook entry on upgrade fails a test, not an
install; `aerie version release` refuses a version that has none at the
tree's state. A dev build is held to it as well (23 Nov 2026): installs
upgrade from dev builds too, and two shipped at a state no snapshot had
been taken at.

**A migration that fails stops the start and puts /config back (13 Nov
2026).** A migration that raised was one line in the log and the new build
ran on state half changed, to be tried again at the next start. The
operator's choice: the copy taken before the first migration is put back,
what the failed start wrote is kept aside, a note in /config says which
build, which migration and why, and the controller does not start, so the
release from before starts on /config as it left it. The same build is not
tried again until the note is removed: each try would copy the whole state
and move another aside. The boot's check and the supervisor ask the same
question as the server, so the container says the sentence in the
dashboard's place instead of starting the server again. The upgrade suite reads values back, not names:
doing so found a shipped migration that read a file by a name nothing
stores and had changed no install, which its own unit test, written
against the same wrong name, had passed.

**A patch release carries no migration (13 Nov 2026, kept).** Migrations
are one numbered sequence and /config remembers the highest number that
ran. A 0.9.1 that took the next number would stamp /config past the
migrations a 0.10.0 branch already holds under lower numbers, and an
install going from 0.9.1 to 0.10.0 would skip them. Allowing it means
recording every migration that ran by name, a change to the state file, the
start's gate and the downgrade check; the operator weighed that against
how rarely a patch needs to repair stored data and kept the rule. A patch
that meets wrong stored data reads around it in code, and the repair is a
migration in the next minor. Lint refuses a new migration on a patch line.

**A dev build's release is published by its own build, once it is whole
(11 Nov 2026).** Every release starts as a draft so its owner can read it
before anybody else sees it, and the dashboard's Publish refuses one still
short of a file. The git host's own page checks nothing, though, and two dev
builds were published from it minutes after their tags, while their images
were still building; one image build then failed, and that release stayed
out without its stick image and ISO. A dev build has no notes anyone waits
to read, so the press bought nothing and cost that. The tag's last job now
publishes it, and only when every file `.release-files` names is on it; a
failed image job never gets there, and the release stays a draft. A stable
release is unchanged: a draft until its owner publishes it.

**A dev build's list of files is signed in a run of its own, after the
Android app (20 Nov 2026).** Every install checks a file it takes against
the release's signed list, so a release is whole only with it, and the list
must cover every file. The Android app is signed on a controller with the
app's own key, minutes to hours after the tag's run has ended, so no job of
that run can make the list, and no key of the app's is to become a CI
secret to change that. The tag's run therefore ends at a draft, and
`seal-release.yml` makes the list, attaches it and publishes: started by
the controller once it has attached the app, or by a person from the
Actions page. It takes each file on more than the release's own word, a
build attestation by the workflow that builds it or, for the app, its
signature by a named certificate, which is also what lets it replace a
list when the app is signed again. The release key is read by that run and
by one job of the tag's, both in an environment limited to `v*` tags; every
other build ships the agent unsigned.

**A move carries the secrets on a machine of its own, through root, as
plain words (11 Nov 2026).** There the secrets folder is root's and the
dashboard's account can neither read nor write it, so a move left its
`*.env` files and `ssh/` keys to be copied by hand. The operator's line:
the system should handle that, as long as a coding agent has no way to it.
A root helper the controller's account alone may run packs the folder on
the old home and places it on the new. Two things keep that from being a
way to root. What it places is data: the controller's start reads those
files as root, so a line lands only as a secret the start knows by name
with a value that has no shell in it, written out again quoted, and a key
is a plain file. And the account that may run it is the controller's, never
a session's: a coding agent runs as another account, and a move is the
owner's. The install key still travels by its own tick. The controller's start reads
those files by the same rule since: as `NAME=value` lines taken as words,
where it used to run each file as a shell script, as root, so one line
setting `PATH` stopped the controller starting.

## A VM manager beside the Containers page

**VMs are made the way containers are, by the node that runs them, from a
fixed table, under a dial a project sets (21 Oct 2026).** The operator
asked for VMs a project's session can make, looking and asking like the
Containers page. libvirt over KVM on any node with VM host installed, rather
than a hypervisor of AerieOS's own: it is what every Linux distribution
ships and what Proxmox and other KVM hosts run underneath. The agent builds every
virsh and qemu-img command itself from the job's checked fields, so the
controller, and anything that reaches it, names what to make and never a
command line. An OS is a publisher's cloud image checked against the
checksum file the publisher posts, not a copy AerieOS keeps, so the trust
is the distribution's. Windows and macOS are refused by name: their license
is a person's to accept. Each project gets its own NAT network per node and
a firewall of AerieOS's own keeps a VM off the LAN and off other
projects', for the same reason a session is kept to its own containers. A
software-emulated VM is never offered: a node without /dev/kvm says what to
change on its host instead.


## A controller installed bare metal, and its own node

**A controller may be installed on a machine of its own, without the
container, and then use that machine as one of its nodes, behind the same
wall a session meets on any node (the operator, 21 and 22 Oct 2026).**
The container install stays exactly what it is: the image, compose or the
Unraid template, a `local` row that runs nothing (§18 of
[nodes.md](nodes.md)). A bare-metal install is the same controller, run
the same way: the same dashboard, state, verbs and updates, laid out under
`/opt/aerieos` as the image lays it out, with systemd in place of tini
and an env file in place of compose's. It is not a lighter edition, and it
is not a side door: it is the first step of 0.8.0's NAS work, so the
installer, the service layout and the update path are what that work
stands on. The installer is built on the node provisioner rather than
beside it (`nodes/install-controller.sh` sources `nodes/provision-linux.sh`
and the same family files), so every system Enroll node vets is a system a
controller installs on, with the same tag and reasons for the rest. The one
difference from the container install is that the machine can be a node of
itself: the installer runs the provisioner as it is and enrolls the machine
as an ordinary agent row, so session placement, toolchains and the Nodes
page need no special case. It is the one install where rule 2 of
[nodes.md](nodes.md) §0 and §18's "the controller runs nothing" do not hold
whole: the controller's process still runs no session and no build; the
machine under it does, as a node.

**What a session on that node must never reach**, which is the threat model
the wall is built against. The adversary is a Claude session on a project
bound to the controller's own node, and the code it writes that a job then
runs. It must not read the controller's state (accounts and their password
hashes, the dashboard's sign-in tokens, the node tokens, git credentials,
signing keys), its env file, its secrets (the stash in the run folder under `/run`,
the files the secrets folder holds, the deploy keys and the runner tokens
root keeps), nor sign with the deploy-key agent; it must not reach the
controller's process (signals, ptrace), its loopback-only ports (the
terminals' ttyd, which takes no credential because the dashboard's proxy is
its gate), nor its Docker. How each is held:

- **Accounts.** The controller runs as a service account of its own
  (`builderbot`), which owns the state and the workspace. The node's session
  account and job account are other uids, in none of the controller's
  groups, in no docker group, with no sudo but the one command that starts a
  view (`bb-session`). On this node the job account is kept out of the
  docker group, which every other node puts it in: docker is root on a
  machine with a daemon, and the root here is the controller's. Its
  containers are the root agent's instead (9 Nov 2026): the agent runs
  docker on the system's programs alone, from a folder under `/var/lib` only
  root opens, and the job account stays off the daemon. A session's build
  there waits for a person whatever its dial says, since a session writes
  the compose and a compose is root on this machine; what a compose asks of
  the host, the controller's own folders named with it, is shown once to
  the person who presses. It opens no Shell in a container, whose terminal
  runs from the job account's store.
- **Files.** The state is 0700, the env file 0640 root's and the
  controller's group's, the run folder under `/run` 0700 root's, the deploy-key
  agent's socket in a folder only the controller's group enters.
- **The view.** `bb-session` reads the wall the installer wrote
  (`/etc/bb-session.wall`) and covers every folder it names with an empty,
  read-only mount, after the covers every node already has (the projects
  share, other projects, the daemon's socket); the session's PID namespace
  holds only its own processes.
- **The network.** A session there runs in a network of its own, which
  reaches the controller only at the address and port a remote node uses;
  the loopback it sees is its own. A job runs on the machine's network, so
  the controller's loopback ports refuse every account but the controller's
  and root's (an nftables table the installer writes).
- **Failing closed.** `bb-session check` refuses, and so no session starts
  and the node says why, when this machine carries a controller and the wall
  file is missing, when a folder it names is readable by the session or job
  account, when either account is in the docker group or the controller's,
  when the session network is off, or when the loopback guard is not in
  place; `bb-session enter` asks again and checks each cover inside the view
  before it drops to the session account, the way the bb-sandbox stamp
  fails closed. The Doctor and the node's row say it in words.

What it does not do: root on the machine is the operator's and holds
everything, as it does on any node; what the dashboard lets a signed-in
person ask of the controller's own daemon is what it lets them ask on a
container install, no more. The record it amends: [nodes.md](nodes.md) §0
rule 2 and §18 for this install alone, and the provisioner's and
[sandbox-vm.md](sandbox-vm.md)'s opening: the controller stays the container.

## Coding agents beside Claude

**Codex CLI and Copilot CLI are agents of their own, held to everything a
Claude session is, through one table (22 Oct 2026).** The operator asked
for ChatGPT's and GitHub's coding agents usable the way Claude Code is, from
the same buttons. Every place that said Claude asks `agents.py` which agent a
session name, a terminal argument, a job or a census key is, so a second
agent is a row, and Claude's adapter is the one that behaved as before. Each
agent is installed, updated and signed in on a node by the person, from the
Library and the Installed page, never by the provisioner and never by a
session; the vendor's own installer and device login run on the node, and
the controller keeps only who each node said is signed in, never a token.
A session's name carries its agent and an agent other than Claude works in a
worktree of its own on `<agent>/<name>`, so one person's Claude and Codex
sessions on one project meet through git as two people's do. The guards are
the agents' own hooks running AerieOS's, the dials say "Agents may" and
hold for every agent alike, and a conversation is kept beside Claude Code's
at the end of every turn and resumed only in the agent it is with. What an
agent has no hook for is said in the project's settings rather than implied.
Steps 12 to 14, a model router and an open agent for any model, wait for
0.8.0 (the operator, 22 Oct).

**How a shipped agent is installed is its pack's recipe, and the catalog's
copy wins when it is newer (11 Nov 2026).** The recipes were a table inside
the node agent, so when OpenCode's installer moved where it puts its program
the fix was a release of the agent, and every install waited for it. The
operator's point: with the agents published in the catalog, a recipe kept
anywhere else is hard-wired. Each agent's manifest now carries
`agent.install`, the controller hands it to the node with the job, and the
catalog's signed index can pin a newer one, which every install then uses
with no release. Two limits keep that from widening what a catalog can do.
A recipe is one shape, the vendor's installer over https handed to a shell
with plain arguments, and both the controller and the node refuse anything
else, so the catalog can move an installer's address, its arguments, its
variables and where the program lands, and nothing more. And the catalog's
recipe is used only when its `rev` is higher than the release's, so a
catalog left behind never undoes what a release fixed. The node keeps its
own table for a controller that sends no recipe.

**A higher rev never buys a weaker hold, and a piped installer is no
recipe (21 Nov 2026).** A catalog's row or recipe replaced a shipped one
on its `rev` alone, so whoever could get an index signed could put a
command that fetches as it runs in the place of a pinned download, on
every install at its next Library read, with nobody told. What a recipe's
downloads are held to is already one word worked out from the entry
(`pinned`, `installer`, `open`), so the rule is that word: the catalog's
is taken only where it is held to as much as the shipped one, and one
held to nothing replaces none. The `script` form of an agent's recipe, a
vendor's installer handed to a shell as it arrives, held nothing by
construction and no shipped recipe had used it since pack format 5, so it
is refused as a shape. Each replacement is a line in the audit.

**Every coding agent is a pack, on one path (8 Dec 2026).** The agents a
release carried were rows of a table with install and sign-in jobs of
their own and their versions in the session's facts, while an agent from
the catalog was a pack in the toolchain store, reported with the
toolchains. Every place that read one of the two missed the other: an
agent installed and signed in from the catalog was not offered by Start.
So there is one path, and the other is removed rather than kept beside
it. The five a release carries are packs like anybody's
(`packs/agents/`, pack format 7), kept as packs when the controller
starts so an install with no network has them; each is installed, updated
and removed by the toolchain job into a node's store, signed in by one
pair of jobs, and read on a node from one list of rows the bundle
carries. A row is made from a manifest by one function, so no code can
ask which kind an agent is, and a lint check refuses the names of the
second path. A node set up before this moves by itself: its older copies
run until its store holds the agent's pack, and are then taken away. The
store is the job account's and read-only in a session's view, which is
what the root-owned copy was for.

## The repository laid out by part

**The tree is laid out by what each part is, before the platforms and the
installed edition land (the operator, 21 and 27 Oct 2026).** `apps/` holds the companions a person installs (the phone
app, the editor extension, the Windows companion), each released by its
own workflow and offered as a card in the Library; `platforms/` holds each place
the container edition installs, its template and generated files (Unraid
today, each NAS as its page is written); the installed edition's own parts
(`host/`, `modules/`, `installer/`, `image/`) land beside them as they are
built, and the official tool packs under `packs/`. The product stays where
it was: `scripts/` the controller and the agent, `nodes/` what runs on a
node, `config/`, `docs/`, `lab/`, `test/`, `tools/`. Each file moved with
`git mv`, so its history is one line; every path that named one came along
in the same change, and `docs/layout.md` names the new rows, which
`bb lint` holds to the tree. No copy was kept at an old path: nobody is
known to install from the template's old URL, and the changelog says where
it went. With the catalog the layout spans two repositories:
aerieos keeps everything a release ships, aerieos-catalog what
changes between releases (the index, its signing, the community packs and
their vetting).

## A NAS without a storage engine

**The installed edition stores data the way the kernel and its daemons
already do, and AerieOS manages them from Python without ever being the
data path (the operator, 18 to 27 Oct 2026).** Two storage profiles are offered, each said for what it gives up:
ZFS pools (mirrors or RAIDZ2, the default for matched disks) and an
an array of mixed disks (a filesystem per disk under mergerfs with SnapRAID's
periodic parity) for disks of mixed sizes; pools are by purpose, an SSD pool
for AerieOS's hot data and the array for shares, with no cache tier and
nothing moved behind a person's back. Not built: a storage engine, real-time
parity, tiering on bcachefs while its kernel standing is unsettled, and any
path that puts the dashboard between a client and its bytes; every change
to a disk, pool, share or account is a job from the root agent's fixed
table, audited under the person's name. The data services serve with the
dashboard stopped, which a test proves. [nas.md](nas.md) is the design
whole.

## The appliance image

**The installed editions are made from one Debian image, pinned to a
snapshot, with a read-only root in two slots and a named list of what
persists (the operator, 22 Oct 2026: Debian stable and mkosi; the layout,
28 Oct).** Debian over Arch and Alpine because its ZFS is
packaged with its kernel and built against it in the image, so the two never
part; every package from one dated snapshot.debian.org archive, so a build
is reproducible and a security rebuild is a change of one date. The root is
a squashfs with a tmpfs over it, as SteamOS 3's is read-only: an update is a
whole root written into the other slot, and GRUB, the same menu under UEFI
and BIOS as NAS boards need, boots the slot its environment names. What
persists is two things and no more, both on the data partition and both
mounted by the initramfs so PID 1 sees them from its first read: /var, and
/etc as an overlay whose upper half is on /var, so a changed file is kept
and the next image's files still show through. Every partition has a fixed
UUID, the same on every disk AerieOS makes, so a slot is found by what it
is and not by where a firmware put it. apt is diverted to a stub that says
why: a package installed into a root that forgets would be gone at the next
boot without a word, and a package the node needs is the image's to carry.
Debian's own docker in place of Docker's repository, since a pinned snapshot
has to hold everything the image is made of. [image.md](image.md) is the
image whole.

**The ISO is the file a machine updates from, not an installer, until the
installer is on the machine's own screen (the operator, 11 Nov 2026).** A
machine being set up has a monitor, and what it should show there is
AerieOS's own setup: the disk the system goes on, then the machine's disks
as a pool or an array, the way the first page already sets them up. The
console installer the ISO opened asked for one disk in a text menu and left
the rest to a browser on another device, and installed from a VM's drive it
was found not to start at all on a blank machine. So the ISO keeps its place
on each release, since every running AerieOS updates from it, and loses its
Install entry; a new machine starts from the USB edition. The installer to
come is AerieOS's setup page in a full-screen browser on the machine,
rather than a separate installer program with its own partitioning screens,
so storage is built once; the console installer stays in the image behind
the kernel's command line, for a serial line and for the build's check that
the ISO lays out a blank disk.

**The ISO installs from the machine's own screen (the operator, 30 Nov
2026).** That installer is built: the medium's Install entry runs AerieOS
from the medium and shows one page on the machine's screen, in a compositor
that holds one window and a small browser, on a terminal of its own so the
console's login is never taken. The page is the dashboard's, served to that
screen alone and to nobody on the network, and it asks one thing, the disk
AerieOS goes on; the work is a job of the machine's own node, which lays
the disk out with the script that made the image and which its agent
refuses on any other start. No account is made from the medium: what was
made there would be gone at the restart, and a first page open on the
network while every disk of the machine is attached is the one thing the
console installer was kept from. The owner, the machine's name and its
disks stay the installed machine's first page's, so they are built once.
The entry starts by itself after a count, since a medium put in a machine
is there to be installed from and nothing is written until a disk is
picked and the loss ticked. The console installer stays for a machine with
no screen and for the build's check.

**The root is sealed with dm-verity, and the seal's hash rides in the initrd
(28 Nov 2026).** A slot's root was a squashfs the kernel mounted as it
found it: a failing disk, a write to the wrong partition or a root edited
from another system was used without a word. The root's hash tree now
follows the squashfs in the same file, so one file is still one slot and
whatever copies a slot whole (the disk's layout, an update, a kept older
version, the stick's copy in memory) carries the tree with it. The tree's
root hash is put on the end of the initrd that boots the slot rather than
on GRUB's command line or in its environment: nothing in the boot menu, the
slot tool or an update's writes to GRUB had to change; an older agent that
writes a newer image still writes a sealed slot whole; and when the kernel,
the initrd and the command line become one signed file, the hash is inside
the signature with nothing more to do. A block that goes bad while the
system runs is an I/O error for what reads it, not a panic or a restart: a
machine that serves files with one bad sector on its system disk keeps
serving them, says so on the bell, and is put right by an update. An
update checks the root against the hash itself, in the agent's own code,
before the other slot is touched and as it reads back, so the check does
not depend on what the running root happens to carry. What the seal is not
is a chain from the firmware: that is the signed boot path, which is its
own piece of work, and [security.md](security.md) says what holds until
then.

## The node system, built in phases

[nodes.md](nodes.md) names the parts of the node system by number. This is
the plan those numbers come from, as it was written, with where each phase
landed.

Each phase leaves a working system, and each is independently useful. The
core track is unchanged from the first pass; the enterprise track is new and
explicitly gated.

**Phase 1: the seam, with nothing visibly changing.**
A `nodes` module, the SQLite store and migration files, a node record for the
controller (`local`), principals + the audit table on existing mutating
endpoints. Everything that runs work asks for a node and always gets `local`.
`DOCKER_HOST` migrates into an `ssh` node. Read-only node list. The operator
notices nothing.

**Phase 2: Tools → Nodes, and multiple Docker hosts over ssh.**
CRUD, capability toggles, labels, test, drain, remove. The sandbox VM becomes
an ordinary node. The Docker manager gains its node picker and per-node
caches; the space dialog gains its Nodes group; the gear graduates to the
Settings tab as the first controller-scoped settings arrive (§13). Delivers
"more than one Docker host" with no agent written: worth doing even if
nothing later happens.

**Phase 3: the agent, enrollment, and the numbers.**
Single-file Python agent, systemd unit, one-time tokens, `hello`/long-poll,
heartbeat and census, **metrics included** (§9): CPU, memory and per-store
headroom ride the heartbeat from day one, because they prove the channel with
something the operator actually wants to see. Job type `exec` only. Nodes may
be `agent` or `ssh`; both work. **Stop and reassess here**: this is the phase
that changes the space's shape.

**Phase 4: jobs and the queue.**
The job model, placement function, streaming logs, concurrency, cancel,
drain-aware assignment. Move the Docker manager's compose actions onto it, so
"rebuild" is a job with a log rather than a module global. The Jobs tab.
`/healthz` and `/metrics` land here, with something to measure.

*Where phase 4 landed it:* the rows are the queue; there is no in-memory
list to lose. A job is placed by an explicit node or by a selector over
capability, labels, pool, `os` and `arch` (the node record carries the last
two as columns now, from the census), checked against the live registry when
it is queued so an impossible selector is refused with the selector in the
message, and frozen onto the row when it is taken. Two runners serve one
table: the agent takes `exec` and `self-update` on its own node; the
controller's runner (`jobs.py`) takes everything else: every `compose`
action, and `exec` on a node with no agent, run over ssh from here: through
the same `job_next`/`job_log`/`job_result` the agent uses, so the rows cannot
tell which served them. Concurrency is counted from the rows per node.
Cancel is a flag on the row: the agent hears it on the wire, the controller's
watcher turns it into a kill of the held process group, and the row moves
when the runner reports it stopped, not when the button was pressed. Logs
fold (a progress frame supersedes the last of its kind) and are held back at
most two seconds, so a pull is a log that moves rather than a transcript. A
job this process was running when it died is failed as lost at the next
start. The Docker manager's Up, Down, Rebuild and Remove are compose jobs,
busy per instance rather than per dashboard. The Jobs tab and `aerie jobs` read
it; `/api/v1/healthz` answers without a credential, `/metrics` with one.

**Phase 5: the node configuration plane.**
Storage roles, mounts and network editable from the Nodes tab (§12), applied
by the agent as `system` jobs (which is why this sits after phase 4) with
the commit/confirm rollback for network changes. Deliberately **before** the
toolchain store and caches: they consume the roles this phase makes editable,
and building them against provision-time-only roles would bake the ssh-to-fix
workflow in for another year.

*Where phase 5 landed it:* §12's closing paragraph. Agent 3 adds the
`system` job type and three census fields (`sandbox`, `mounts`, `network`);
the protocol's verbs are unchanged.

**Phase 6: workspace, caches, artifacts, and the toolchain store.**
Dirty-tree snapshots, per-node caches with size/clear, artifact upload +
provenance chain, the read-only workspace browser. The toolchain installer
gains its node picker; toolchain installs become jobs against each node's
toolchain store, gated on reported headroom. `package-build` becomes real: an APK
compiles elsewhere and lands in the Artifacts tab.

*Where phase 6 landed it:* §6's closing paragraph. Agent 4 adds the
`toolchain` and `cache-clear` job types, workspaces for jobs with a source,
`used_mb` on the stores and toolchains found in the toolchain store.

**Phase 7: services.**
The Actions runner as a per-node managed service with per-node labels,
installed/removed from the Nodes screen.

*Where phase 7 landed it:* the fold on a sandbox node's row grows a *CI
runner* section. Install is a `system` job with `apply: runner`: the agent
fetches GitHub's runner for the node's architecture into
`/var/lib/aerieos/runner` (the release the controller's pin names, since
20 Nov 2026, and unpacked only where the file is the pinned bytes; the
newest release as GitHub named it that day, before), asks the controller
for a registration token
through the new `runner-token` agent verb: minted on request from the
root-only stash by the same helper the container's runner uses, audited,
never stored; the PAT stays here: registers as the enrolled account with
labels `aerieos, self-hosted, linux, <arch>, <node name>` plus any typed,
and installs and starts it with the runner's own `svc.sh`. Remove
deregisters with a removal token first. The census reports every runner
(`services.runners`, one per git host: its slot, registered as what, with
which labels, listening or busy, and `services.actions-runner` as the first
of them for a controller from before the list), the node record keeps what
was asked for under each slot, and `aerie
ci-labels` lists every label the registry knows; this box's and every
node runner's, with `--write` regenerating `.github/actionlint.yaml` from
it; `aerie lint` notes a declared label no runner carries. **A space's CI
node setting decides where its jobs land by label**: the workflow's
`runs-on` names the node, and nothing else can, because GitHub places the
job, not this controller. The controller's own runner was retired on 5 Sep,
by the phase's own rule: only after a node runner had taken a real job (3 Sep,
a smoke test on a node) and every workflow in this repo had moved there.
`runner.sh`, its supervision, its verb of the command, the image's install step and the
five `RUNNER_*` settings all went in one change; the Runner card is a view of
the nodes' runners now.

**Phase 8: deploy targets.**
Modes `lan` and `funnel`; the `route` record shaped for `public`.

*Where phase 8 landed it:* §7's closing paragraph. Agent 6 adds
`apply: funnel` and tailscale to the census.

*Amended 20 Dec 2026:* `funnel` is gone, with its job and the census's
tailscale part: it needs a tailnet of the person's own to prove, and a
public release carries what has been used for real. A container is
reached at `lan`, and `public` stays the record's unbuilt mode.

**Phase 9: device hosts.** Required, not optional, since §18.

*Where phase 9 landed it:* `aerie emu` goes to the space's node when it has
one (`AERIE_EMU_LOCAL=1` keeps a verb on a box that still carries its own
emulator): the verb is an exec job whose spec carries `aerie` argv instead of
a command, and the agent runs this very `aerie` from the bundle in
`<data>/emu/<project>` with the node's store as its SDK, so `sdk_env()`:
`SDK_ROOT`, `ANDROID_HOME` at the store's `android/`, `JAVA_HOME` at its
`jdk/`, the tools on `PATH`, AVDs under the data store. Inputs come from the
space's `dist/` by name through the new `file` agent verb (an APK for
`aerie emu install`); what the verb writes comes back through the outputs
globs like a build's. Two catalog rows bootstrap a node for Android:
`jdk` (Temurin 21) and `android-tools` (sdkmanager, linked in as
`android/cmdline-tools/latest`), after which `android:emulator` and the
system images install through them; `aerie emu add <api>` makes the AVD.
New verbs on both sides: `create`, `install`, `shot` (a screenshot into
`dist/emu/`), `gfx` (gfxinfo framestats into `dist/emu/`). The census
reports `emulator` among the toolchains. Not proven: an emulator booting on
a real node: the tests run `aerie emu list` from the bundle against an empty
store; the first `aerie emu add` on the VM downloads a system image and is
worth watching. Interactive network adb was not needed for the verbs that
exist, and is left unbuilt. Bug #17 (the headless Xorg dying) stays this
container's until the local emulator goes with phase 10.
Job-scoped emulation first: instrumented-test jobs that boot an emulator on a
GPU node for the life of the job and return results as artifacts: no network
adb involved. The GPU display arrangement is `bb-sandbox gpu` on a node that
has the card, pressed from its Nodes page; the driver alone, for compute
as well as the display, is `bb-sandbox gpu-driver install|remove`, pressed
from the driver's card in the Library and its row on the Installed page, and the container toolkit
under it is `bb-sandbox gpu-container install|remove`, which adds or takes
away NVIDIA's package source and has Docker reload its configuration. The interactive `device-host` service (a
long-lived emulator a session reaches over network adb) is designed in §2 and
built only if the job-scoped path proves insufficient.

**Phase 10, the lockdown.** After phases 6, 7 and 9 and never before them:
the image drops the compile and emulation toolchains, the local node loses
`package-build`, the session's settings file closes Bash to an allow-list,
and every `aerie` verb that ran something here submits a job or refuses with
the reason. §18 has the argument and the honest limit.

**Running through every phase: the unhardwiring (§11).** Each phase moves the
env vars it touches into the DB-backed settings, seeds-then-owns, and shrinks
the five-places list in the same commit. Phase 2 starts it with the settings
the new tab exists to hold; nothing waits for a dedicated migration phase,
because there is not one.

**Enterprise track**, not planned. There is no enterprise deployment today
and pretending otherwise would put speculative code in the core; this list
exists only to show that each item lands on a seam above without touching
anything, and the order is a sketch of how it would go if the fantasy ever
grew a name. The binding part of this document for enterprise purposes is not
this list; it is §15, the doors.

- **E1: Postgres** (the storage rule from phase 1, every statement through
  db.py's few calls, is what keeps that change small).
- **E2: bulk enrollment + approval queue + agent self-update + the Go
  agent.** The fleet phase.
- **E3: OIDC/SSO + roles** (admin/operator/viewer, then per-pool) on the
  principal/authz seams; the audit view.
- **E4: scale-out listener** (websocket/async or gateway) when connected
  agents approach the long-poll ceiling; S3-compatible artifact backend;
  active/passive HA runbook.
- **E5: `public` preview routing** (Caddy + wildcard DNS) where an org wants
  review environments.
