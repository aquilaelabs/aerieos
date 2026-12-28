# The dashboard

The dashboard is the page the controller serves on port 7680: a rail of
pages down the left edge (a bar along the foot on a phone), a top bar, the
page on show, and the dock at the foot of every page, which holds the
terminals and the chat. This doc covers signing in, finding your way, what
the page tells you (toasts, the bell, notifications, the doctor), its color
schemes, and the dock and its terminals. Each
group on the rail has a doc of its own: [projects.md](projects.md) and
[notebook.md](notebook.md), [building.md](building.md) and
[toolchains.md](toolchains.md), [containers.md](containers.md),
[machines.md](machines.md), [sessions.md](sessions.md) and
[people.md](people.md).

## Signing in, on one port

It serves everything on `7680`: the page, the API, and the browser
terminals, which are websockets at `/termws` on the same port, so one
sign-in covers them all. Signing in is a login page that sets a 30-day
cookie (a real form, so password managers work) not the browser's own
credentials dialog, and there is no second prompt for the terminal port
because there is no second port. The sign-out button, last in the header, ends the session (`/logout` does the same).

Only the dashboard port is published. A terminal is xterm.js in the page on
a websocket at `/termws`: on the controller the dashboard runs bb-tty in a
pty of its own, and for a node it carries the socket, signed, to the node
agent's screen relay. So the browser asks for credentials once, the router
needs one port, and credentials are checked in one place: the cookie or basic
auth this server already verifies. curl and scripts can skip the
login page entirely: basic auth is honored preemptively on every request
(`curl -u user:pass ...`), there is just no `WWW-Authenticate` challenge, and
that header is exactly what made browsers pop their own dialog.

The dashboard's own API runs commands from a fixed list; it takes a macro name,
never a command string, and the list is `aerie`'s own commands rather than anything
the page can compose. The one exception is a **custom command**: a list of
lines the controller holds in its state (`custom-commands.json`), typed by its
id into a tty the person is already sitting at with a full shell. No request
stores or changes one. Nothing runs in the dashboard's process either way, and anything else belongs in the terminal, which is one port
away and honest about being a shell.

## The rail and the pages

**The page is a rail, a top bar, a page on show and the dock.** The rail
down the left edge is eleven groups, each one press, in this order:
**Home**; **Spaces** (Spaces, Analysis); **Build** (Library, Emulator,
Phone); **Containers** (Containers, VMs, Kubernetes); **Controller** (This
controller on a bare-metal install, Settings, Network, Keys, Audit);
**Machines** (Nodes, Storage, Installed, CI runner, Files);
**Sessions**; **Jobs** (Jobs, Schedules); **People** (Users, Roles);
**You** (Profile); and **Help**. A group with several pages shows them as a sub-nav at the top of
its page. A page an account's grants forbid is not drawn: People only for
an account that may read accounts, the Controller group only for one that
may read the controller. Every page has an address (`#/containers`,
`#/machines/nodes`, `#/spaces/NAME/roadmap`), so a reload, a shared link
and the back button land on it. A page a press opens rather than the
sub-nav (nginx and Scanners from their rows on Installed, a Library
entry's page, an installed thing's page) wears a small top header whose
Back returns to the page it came from. Terminals and the chat are the
dock's, at the foot of every page. On a phone the rail is a bar of five
across the foot in the same order (Home, Spaces, Build, Containers, and
More for the rest), and every page is the one page area above it, with the
dock at its foot. The search in the top bar jumps to a page, a space, a
container or a node as you type; it does not search inside notebooks.

**The Machines, Build and Containers groups wear one header over their
pages**, in a space's shape: the node picked once where a space's name
is, with when it was seen, where it dials in from and its agent beside it,
and the group's sub-nav under it with the group's own actions at its right
(Machines: New VM and Enroll node). Every page of the group
follows that one pick and has no picker of its own, and no page names the
node again under the header. A sub-tab says *not here* when the picked node
lacks what it needs (no Docker, no Android tools, no CI runner yet).

**Every page's top reads in one order**, each part there only when the page
has it: a notice, the page's head (its name, its state as pills and its
facts), one status line of what it holds now, then the control row with the search at the left
and the page's buttons at its right, the filter chips under the search
(the big ones with counts, which narrow a list), and the small jump chips
directly over the sections they scroll to. A notebook view reads the same,
its status line first. Home alone keeps number tiles. A single action sits in its head's top-right corner or
beside the words it belongs with, never on a line of its own; on a phone
the search keeps its buttons on its line while they fit.

A **dialog** is put away by its Cancel or Close, by Escape, by a press on
the dimmed page around it, or by Back, which closes the dialog and leaves
the page under it where it was; the focus goes back to what opened it. The
one exception is the dialog that shows a node's one-time enrollment token:
a stray press and Back pass it by, so the token is not lost before it is
copied.

A **question** is asked only where a yes costs something: it deletes or
overwrites, it cuts off somebody's work (sessions end, a machine restarts),
or it grants more reach. Rebuild, Up, Down and Stop on your own containers
just run. One press asks once at most: when a rebuild's compose file both
reaches past its own directory and runs something new beside the app, both
are listed in one question under one button. On a phone a question is a
short sheet at the foot of the screen, as tall as its words, and a press on
the page above it is Cancel.

**Help** is these docs, read in the wiki's reader: listed in the docs
folder's README groups beside the one open (a picker above it on a phone), a
long one opening on its contents, a link to another doc opening it in place
at its own address (`#/help/install`), and a search across all of them as it
is typed, each line found opening its doc at the section it is in.

## Home

**Home is the landing page**, and the one view that fits on
one screen. Across the top, six tiles count the whole install: the nodes
online of those enrolled, the containers running of all of them, the jobs
running (with how many failed today), the sessions open, the
updates due and the spaces whose CI is red. Each is a link into the page
that holds the number. The machines and their containers are counted only
for an account that may read the Nodes page; a node that has not answered
within a few seconds counts as unknown and the tile says "as last seen".
Under the tiles, Attention is the bell's own rows (what needs you, a red CI
run or a file changed in two places, then what can wait, a node behind),
dismissed there as on the bell, and
Last jobs is the ten newest, each opening its row on the Jobs page with
the log open. Under those, your favorite spaces, each with its
repositories, its session state and the one notice it carries; the star by a
space's name on the Spaces page makes it a favorite or takes it off, and the
Spaces page's Favorites chip narrows its grid to them. Favorites are each
person's own. Home reads its numbers when
it opens, and the queue's again when a job moves; the containers are asked
only on opening, and nothing is read on a timer. A browser with nothing open lands on it.

## What the page says

**A toast** is one of a stack at the
bottom left of the page, beside the rail and above the dock's line (across
the screen on a phone), the corner that holds the fewest controls; while a dialog is
open it stands beside the dialog's box instead, or at the top of the
screen letting presses through where there is no room beside it. The
newest is at the foot and there are at most four, each with its kind's icon and its own ×. It goes after four seconds, seven for a warning or a failure, and stays
while the pointer is over the stack. A job started from the page (an agent
update, a toolchain install) gets a toast of its own that stays while the
job runs, says its state and its step as the queue reports them, and takes
the outcome's tone when it ends; how it ended is on your history, with the
page open or shut. The rest of what a toast says is gone with it, but for a
failure, which stays under the bell's Recent while the page is open.

**The bell** in the header says how many things need you, and nothing else:
gold while something waits on your answer, red while something is only
broken, no number when neither. An update that waits lights nothing. Pressed,
it opens on three groups. **Needs you** is what waits on an answer, every ask
pinned at its top with **Approve** and **Deny** on it (a request to reach the
phone, a container, a root command, a release), invitations, a coding agent
on its own question and a notebook holding a session's changes under them;
then what stops work or has to be looked at: a red CI run, a session an
outage held, a disk failing, a node from another compatibility window, a
coding agent's sign-in read by something else, a node short of room, a backup
that failed. What stops being true leaves by itself. **To do** is what
can wait, such as a node whose agent has an update, each with Dismiss; one
that is broken keeps its red bar. **Recent** is the latest five of your
history. The bell stays open after an answer while another still waits.

**The Notifications page** (See all, at `#/notifications`) has all of it.
Needs you and To do come first, when anything is in them, each ask with its
answer on the row and the long part (a compose file, the lines a push
flagged, a release's notes) whole in a box that scrolls inside itself.
**History** follows, by day. The controller writes it, once a minute and as
an ask is answered, so it is whole with no page open: what broke and, on the
same entry, when it was over; each ask, who answered it and how what it
allowed went, or that nobody did; how a job you started ended; and what you
put away, with **Show again**. Each entry leads to what it is about. Search
it by words, or narrow it with the chips: problems, requests, jobs, what was
put away. Clear history empties it, or Clear with a chip on that chip's rows,
asked first; nothing that needs you is cleared. The latest 500 are kept. What
a page says about a press, a pop-up, is not on it: a failure stays under the
bell's Recent for as long as the page is open.

**`aerie doctor`'s verdict** is the dot right after the bell, green, amber or
red for the worst check. The server runs the checks in the background every
30 minutes. Pressing the dot opens a compact panel with the bell's manners
(Escape or a press elsewhere closes it): each failure and warning as a line
saying what is wrong, how many other checks pass, when it last ran, a ↻ that runs
`aerie doctor` now, and **Controller settings** at its foot. That opens the
full verdict, the Controller section of Controller settings: every check
with what it said and the fix hint from `aerie doctor`'s own output, and the
passing checks as green chips. An account that cannot open Controller
settings has the full verdict in the panel itself. A plain user's panel
carries only the lines that are theirs to act on (whether a node can run
their session); the runner tokens, ssh keys and the docker daemon are an
administrator's.

The **About** control beside it is the version, and where the header is too
narrow for a version string it becomes a **?** rather than a truncated number
that answers nothing: either way the popup behind it carries the whole stamp,
and behind one switch, a **getting-started guide** and AerieOS's
**changelog**. The guide is [start-here.md](start-here.md) itself, read
through Help's docs, so the two never say different things; its last
section, for administrators, is left out for anybody else. The
panel opens itself twice in an account's life: on the guide the first time
the account signs in, and on the changelog once after every image update,
with a line under what is new since that account last looked. Closing it is
the acknowledgement.

The changelog there is **what is unreleased plus the current minor's own
releases**, each release under the categories it was filed into, and a line
saying how many earlier releases it is not showing. The question it answers is
"what changed in the build in front of me"; the file it reads keeps every
release forever and is where the rest of them are. Cutting a new minor takes
the previous one off that page in the same gesture, with nothing pruned.

## Color schemes

**Under the gear in the header, Dark, Light or System, and twelve color
schemes**, with Profile below them; each scheme has a dark half and a light
one. Nostromo is the ship in both: its dark half the metal corridors, near-black
steel in square plates lit along their top edge, under one amber lamp; its
light half the brighter rooms, pale panels with wide round corners and the
hazard marking's orange. Dark is the page read in a dim room beside a
terminal; Light is the same scheme with the page near white, the ink dark
and the accent pulled down to read on it; System follows the device as it
changes. A terminal whose Colors are the dashboard's scheme (Profile, Your
terminal) takes the scheme's ground, text and accent with it, on the press.
The switch is applied on the press like a scheme, kept in the
browser so the first paint is right, and on the account so a browser that
has never seen it starts the same way. A scheme is nine custom properties:
every rule in the stylesheet draws from them, and the button and accent families are mixed
from the scheme's own panel and accent (`color-mix`, with flat fallbacks), so
a recolor reaches the sub-navs, the primaries and the active states rather than
stopping at the background. Each swatch is defined for `.sw[data-theme=…]` as
well as for the page, which means the preview *is* the palette rather than a
second copy of it that can drift.

**Nostromo** is the one that is more than a recolor: the ship's interiors,
the metal corridors in its dark half and the brighter rooms in its light
one. Every raised surface is a plate with its own edges, a card's head
carries a rivet at each corner in the dark half, labels are in capitals, and
what is chosen (the group in the rail, a chosen pill, the primary button) is
filled with the accent alone: the lamp's amber in the dark half, the hazard
orange in the light one. It is drawn with the stylesheet's own tokens; no
picture is loaded.
Its capitals aside, nothing in it moves the layout.

The scheme is kept the same way: in the browser (`localStorage`, `bb.theme`,
with the account it was picked by) so the first paint is right, and on the
account so another browser starts with it. A browser whose stored choice was
another account's takes this account's own on the next poll. It is applied
from a block in `<head>`, before the first paint, which a value fetched from
the server could not be without a flash.

## Which build is serving it

The container's uptime **and which build of the image is serving it** are
both in the bar of the Controller settings page, and the build is again the
About control in the header, whose popup carries the whole commit and the time it was
built. The two are different questions: a NAS's container keeps running
whatever it last pulled, so "up two hours" says nothing about whether a fix
merged an hour ago is in there, and inferring one from the other is a good
way to spend an afternoon debugging a bug that was already fixed. `unstamped`
means the image was built outside CI. `aerie status` prints the same line first,
and `aerie drift` is the other half: what a checkout has changed that the
running container is not serving.

## The dock and its terminals

**The dock** is the foot of every page. Shut, it is one line: **Chat**
(with its unread count), then each open terminal as a tab (an agent's
session with its state dot, a space's in that space's color), then
**+** for a new shell and the chevron. A press on a terminal brings the dock
up with it, half the area to begin with, and dragging the line changes that
height, which this browser keeps. The chevron puts it down again and the
terminal keeps running behind its line. A tab held and dragged takes a new
place on the line, and **⧉** opens the terminal in front in its own window.
The page above stays whole: clicking into the terminal gives the dock the
keyboard, a press on the page gives it back.

**On a phone** the dock up is a sheet over the whole page, above the
bottom bar, and opening a page puts it down. Under the terminal sits its
hot bar, below. The dock's line carries each session's dot, amber if it is waiting on you, blue while it works,
as each space's card does.

The dock starts with one terminal (**workspace**, a shell at `/workspace`),
and every shell or agent's session you open is another tab on its line.
Every one, the workspace one included, can be minimized; a dock with none
is its line alone, and **+** starts over. On a desktop the terminal in front
can also be popped out into its own window (the ⧉ on the dock's line): its
tab stays, its pane blank with **Reattach**, and closing the window brings
it back on its own. The window is the terminal on a page of its own
(`/terminal` on the dashboard's port), so closing the dashboard leaves it
working. It wears the look you saved under Profile, Your terminal, and
follows one saved, or a scheme switched, in this browser while it is open.

- **Start agent** on a space opens a chooser of the coding agents, one
  session of each per space. While yours runs the button reads **Manage
  agent**, in green, and the chooser offers **Open** (its tab), **Restart**
  and **End**. If none runs but the space has a previous conversation, you
  are offered to **resume** it or start a **new** one: the tmux session dies
  with a container restart, the transcript does not.
- **Shell** opens *another* terminal at the space path every time you
  press it, so you can have several side by side. **+** on the dock's line
  does the same for `/workspace`.
- **−** on a terminal's tab minimizes it, and asks nothing. The terminal
  keeps running and is listed on the Sessions page, where **Open** brings it
  back; an agent's session is the same, the conversation carries on without a
  tab. Nothing is lost, so nothing is asked.
- **×** on a terminal's tab is the stronger thing: it ends the session,
  after the same question the Sessions page's End asks, and closes the tab
  with it. **Middle-clicking** the tab does the same, the way it does in a
  browser.

**A terminal tab closes itself when its session ends.** `bb-tty` execs the
agent, so the terminal's process *is* the conversation. Exit it with Ctrl+C twice, `/exit`,
Ctrl+D, or a crash, and the tmux session goes with it, and the tab closes rather
than holding a dead terminal until somebody closes it. Shells too: one you
typed `exit` in is just as dead.

Nothing is lost by closing it. The transcript is on disk and the space's
Start agent offers to resume it, which is a better way back than a corpse in
a tab: the space knows the transcript id and the dead tab does not.

The rule is *seen alive, then gone*, and the transition is load-bearing: "has
no session" is also true of every tab restored from a saved layout before
anything has started, and of all of them for a moment if a poll ever comes back
empty. Reaping on absence would empty the dock at every boot.

**Switching between terminals is instant**, because the dock keeps the last
three of them loaded behind the one on screen. Rebuilding the terminal instead
would throw the frame away, and the terminal is 700KB of JavaScript that
then has to parse, open a websocket, attach to tmux and draw: a second and
a half of blank pane on a phone, every switch. The frames sit exactly on top
of one another at the same size, which is not just tidiness: a hidden frame
is still an attached tmux client, and tmux sizes a window to its smallest
one, so different geometry would mean the terminals fighting over the width.
The fourth reloads: the ceiling is there because each
one is a live xterm and its own socket, the same reasoning as the cap on
open terminals below. Killing a session also closes its tab, whichever tab
that is: a tab left pointing at a dead session would only offer to recreate
it.

**Tabs are named for where they are.** A terminal reads `sh: <directory>`,
following the shell as it `cd`s; hover for the full path. An agent's tab
reads `<agent>: <project>` (`Claude: alpha`, `ChatGPT: alpha`, `Copilot: alpha`). Two terminals in the same directory carry their number
so they stay distinguishable.

Every terminal runs inside **tmux**, so a dropped connection, a closed laptop
or a reloaded page detaches instead of killing the session. Coming back to a
backgrounded page reconnects **the terminal you are looking at**: the three
kept alive behind it reconnect when you switch to them, because reloading all
of them at once is several hundred kilobytes of terminal emulator apiece and a
phone spent its first seconds back doing exactly that. The **Sessions**
list (Sessions on the rail) is the full list: every terminal and every
agent's session, named the way the tabs are (`sh: <directory>`, `<agent>: <project>`), including the ones you
minimized; the tmux name and full path are on hover.

**Selecting copies.** Release the mouse and the selection is on your system
clipboard, in a shell and in an agent's tab alike, and Copied says so. In a
shell the selection is the terminal's own. An agent's tab keeps tmux's mouse
mode, since its interface wants the mouse: there the agent draws the
selection (Claude Code does) or tmux does, and either sends its text on.
A pane you had scrolled back stays where it was. With text selected, Ctrl+C
(Command+C on a Mac) copies it again and is not sent to the program; the bar's
**^C** always is. Text a program sends to the clipboard is taken only in the
few seconds after your own press in that terminal, and a program that asks to
read your clipboard is never answered. Hold Shift to select past a program
that takes the mouse.

**Scrolling back is the wheel, or PgUp.** The wheel scrolls a shell's history
and an agent's output. At a prompt, PgUp enters tmux copy mode a page up and
PgDn pages forward; copy mode ends by itself the moment you are back at the
bottom, or as soon as you type, so there is nothing to remember (`Ctrl-b [`
still works, and `q` still leaves). Inside a full-screen program the key is
the program's. The PgUp and PgDn keys of the hot bar are the same two keys.
On a **phone** a finger dragged up or down scrolls the terminal too: back
through a shell's history by the line, and as the wheel would in an agent's
tab. A press held on a word selects it, with a grip at each end to widen it,
and **Copy** and **Paste** beside it; a tap still brings up the keyboard.
Where the browser keeps the page from the clipboard (one not served over TLS,
or not allowed), Paste puts up a field: paste into it and the text goes on to
the terminal.

**The hot bar** is the keys a terminal is most reached for, a press each.
On a coding agent's tab they are Esc, Tab, Shift+Tab, the up and down
arrows, Enter and Ctrl+C; on a shell's, Esc, Tab, the arrows, Ctrl+C and
Ctrl+D; every terminal has PgUp and PgDn. Beside them is **Links**, the press with
a chain on it: it lists the links the terminal shows, on its screen and in
the lines before it, each to open in a new tab or copy, or says it shows
none; left open, the list follows the terminal as it is scrolled. A link that runs over several rows is read whole, which is how a
sign-in link a program prints is opened on a phone. A log's tab, and a
session you may only read, have the page keys and Links alone.

At a **desk** the bar floats over the terminal's bottom right corner,
slightly translucent until the pointer is on it; the **›** at its end folds
it to that one handle and **‹** brings it back, a choice this browser
keeps. On a **phone** it is the band at the terminal's foot, read as the
dock's line of tabs is: its keys in a line that scrolls under a thumb, the
ends faded with a round arrow where more lie past them, and Links standing
still at its right. A shell's line
carries the rest of a keyboard's keys past the first few (the other
arrows, Home and End, more Ctrl keys, and the symbols a touch keyboard
hides).

The launcher sets this on the session as it starts one, not only in the config
file, because `~/.tmux.conf` lives on the persistent home and is yours. That is
the controller's own terminal: on a node, an account's session terminals
start on AerieOS's settings alone and do not read `~/.tmux.conf`
([sessions](sessions.md)).
Because the setting is applied per session, a `set -g mouse on` in your own
config does not override it: turn it back on where you want it with
`Ctrl-b : set mouse on`.

**Right-click gives you one menu, the browser's.** tmux draws its own context
menu inside the terminal, and the browser's lands on top of it: two menus for
one click, only one of them dismissable. The browser's is the one kept, so
tmux's is unbound. **Alt+right-click** still opens it if you want *Copy Line* and the
pane commands.

**Which terminals are open is your account's, not one browser's.** It lives
on the container, so opening the dashboard on a phone shows the terminals
the desktop has open, and a change on either reaches the other within a
poll. At most twelve terminals are open at once: each is a full terminal
emulator over its own websocket, so the limit is about browser
memory, not tidiness.

**Terminals survive a container restart, scrollback and all.** tmux dies with
the container, so on the way down the supervisor writes each terminal's
directory and the last 2000 lines of its screen to
`/config/sessions/`, and a startup hook recreates them there and prints that
scrollback back in before the shell starts. Minimized terminals come back the
same way, since they are sessions like any other.

What comes back is the terminal, not what was running in it. A build that was
halfway through went down with the container: restarting it here would be a
promise this cannot keep, and the shutdown kills whatever was running before it
takes the sessions' picture. Sessions are single-pane by construction; if you
split one inside tmux, only the active pane's contents are kept.

**Agents' sessions do not come back.** The conversation ended with the container,
and a session wearing its old name would be a new one pretending otherwise. Its
tab is dropped at boot too, and the space's **Start agent** offers to resume
the transcript, which is still on disk.

## How a view knows to re-read

Every view shows facts it does not own. The roadmap's arrows depend on a
session existing; the Artifacts view's Install depends on a phone being
connected on a node; the Phone page's questions arrive from a terminal. A
view that made up its own rule for when to re-read would go stale, so none
does: `/api/revs` returns one token per thing that can change, a view
registers what it depends on, and it is told:

```js
onRev("phone.asks", () => phFetch());
onRev(() => `dist:${project}`, () => loadArtifacts());
```

**The notebook is on the same clock.** Its halves: the roadmap, the memories,
the rules, the approval queue, the test registry, and the controller's own
settings: each carry a revision here too, so a change made in another window
or by a session shows up on the page you are looking at within a second or two
rather than at the fifteen-second status poll. A view re-reads only when it is
not in the middle of something: a half with an unsaved edit, a staged change
or a write in flight is left alone until it settles, because a poll that
overwrites what somebody is typing is worse than a stale line.

The endpoint is **deliberately tiny**: file mtimes and in-memory counters, no
git, no tmux, no adb, which is what makes it affordable at a second and a
half, where `/api/status` runs git for every space and is affordable at
fifteen. The one thing that is not free, the set of attached devices, is
cached with a floor of a few seconds and refreshed at once when the dashboard
itself connects or disconnects, so pressing Connect is instant rather than up
to that floor late.

**A hidden tab slows down; it does not stop.** That distinction is the point:
a request lands while you are looking at something else, which is the ordinary
case rather than the exception. The poll drops to thirty seconds when the tab
is hidden (browsers throttle background timers hard anyway) and the tab
re-reads *immediately* on becoming visible, so coming back to it is never
looking at a stale page. A pending request also puts a count in the **tab
title** and a dot on the **favicon**, which is as far as a page can go without
asking for notification permission; that is a decision about your browser
rather than about the dashboard, so it is not taken on your behalf.

## Reporting a problem with AerieOS

A problem with AerieOS itself goes to the **diagnostics**, where whoever
looks after this AerieOS reads it (Controller settings, **AerieOS bug
reports**). It is a log, not a
conversation: nothing goes back to whoever sent it, and **Clear reports**
empties it. A session sends one with `aerie report "what happened"`, under the
space's **Agents may: Report AerieOS bugs**. A person sends one from a
space's menu: **Report an AerieOS bug** opens **Report a bug**, with a category to
pick, what happened and how to make it happen, and **Send** puts it in the
diagnostics under that space with its node and the build it was seen on,
marked as from the dashboard. A person's report is heard whatever that
space's Agents may dial says, from a space they are on: an administrator
shown every space but not on this one cannot start a session there, so
its menu has no such entry for them and the server refuses one. A
space's report can carry the reporter's latest conversation on it,
ticked in the dialog: its last 400 KB, redacted, kept as a file of its own
beside the report. The diagnostics name that file, the download beside the
logs is a zip of `diagnostics.json` with a `conversations/` folder holding
each one, and `aerie report conversation N` prints it for a session. The bug in
the header is the same dialog about no space in particular, for anybody
signed in, and the diagnostics list it as general.
