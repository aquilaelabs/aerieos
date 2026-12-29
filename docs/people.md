# People and access

The People group on the rail holds **Users** and **Roles**, for an account
that may read accounts, and **You** holds each person's own
**Profile**. This doc covers the first account, accounts and roles, a
space's owner and its invitations, what each account keeps of its own,
several people on one space, the chat, and a user's console. The design
and its reasoning are in [users.md](users.md).

## The first account

**There is no password setting.** The first page the dashboard serves asks you
to make the **owner** account, and it is the only page it serves until you
have; nothing else is reachable, signed in or not. So open it as soon as the
container is up: until somebody claims it, whoever can reach the port can,
for the 15 minutes after a start that the page takes a first account, a
move or a restore; past that, restart AerieOS to open it again.
The setup page follows: one step, a card with its state
and its own button. A first node cannot wait: **New VM** or
**Enroll node** in its card opens the Nodes page's own dialogs, the card says
when the machine dials in, and **Finish** stays shut, on the server too,
until a node is enrolled, answering and running sessions: a hosting-only node
holds no code, so a space would have nowhere to work or build. The rest is
done from the dashboard after Finish: your name and email on your Profile
(no session starts without an author for its commits), a coding agent from
the Library (none comes with AerieOS) and a first space. Where what grows is
kept and when an idle session ends are not asked; their defaults are under
Controller settings. A public hostname and hosting-only nodes come later,
from the Network page and Enroll node.

Afterwards, `aerie users passwd <name>` changes a password and `aerie users add`
makes the others. `aerie users token <project> [<account>]` mints the scoped
session token a session is given, for proving a node by hand, where
`aerie` reaches the controller with `AERIE_TOKEN` and nothing else; with an
account named it is the token a node-bound terminal carries, which is also
what reports that account's sign-ins to each agent on the node.

## Accounts

The **Users** page (People > Users on the rail) lists the accounts beside the
one picked, whose settings (its name, roles and spaces, profile, git
identity and a new password) are saved together, with **Remove** at their
foot; **Add user**, at the right of the page's bar, adds one. There is exactly one **owner**,
undeletable and renameable; an **admin** can do everything except act on the
owner's account; every other account holds what its roles give and nothing
more: a role given on a space holds on that space, an Everywhere role on
every space and on what belongs to no space (the nodes, their services, the
controller). Only an administrator makes an administrator, and the owner's
account is the owner's alone to change.

**The space list means the same thing for every role; what differs is the
remedy.** A space not on your list is read-only: no session, no shell in its tree, no
notebook edits, no rebuild. An admin is shown *every* space: hiding one
from somebody who administers the box only sends them looking for it, with
the ones they have not taken on marked read-only, and they can add any of them
to their own list themselves. A user is shown only what you give them, and
cannot grant themselves anything. So for an admin the list is a seatbelt
against working on the wrong space; for a user it is the boundary. The
owner wears the same seatbelt: they see every space by role and
work on the ones on their own list; the one difference from an
administrator is that the owner may add themselves to an invite-only
space without an invitation.

**Roles and permissions.** Everything an account may do comes from its
roles, made on the **Roles** page (the operator, 7 Oct). A role is a
**kind** (**Everywhere**, which holds on every space and is the only kind
that reaches the machinery, or **On a space**, given per space and
holding there) and, per area, **Read** and **Write**: Spaces, Space
settings, Releases and versions, Git authentication, File access, Containers,
VMs, Terminal and Deploy (its Kubernetes environments: Read sees them and
what runs in them, Write deploys, rolls back, restarts and scales; every
space owner's role holds it at Write) on a space; Nodes, Clusters (the Kubernetes clusters a space
may deploy to: Read sees them, Write adds, tests and forgets one), Install,
Configure, Curate, Jobs, CI runner, Accounts and roles, New spaces,
Controller and Storage beside them.
**Install** is the Library's and the Installed page's install, update and
remove on a node; **Configure** a service's and a pack's settings on a node,
and deploying or removing a service there; **Curate** the catalog's own
entries every node shares, a pack or an app of your own (before 0.9
the first two were one area, Toolchains). On an Everywhere role the areas
that reach a machine (Nodes, Install, Configure, Jobs, New spaces,
Storage) open on the nodes, CI runner on each runner and Clusters on each
cluster, with Read and Write on each, every one ticked being every node,
those added later included (a new cluster is added on Clusters Write held
on every cluster): a
role with New spaces to write on node-1 alone lets an
account make spaces there and nowhere else, a space made elsewhere or on
no node being refused by name, and the account owns what it makes, so it
holds PROJECT_owner on it. Write needs Read, and an area without Read is not shown. Terminal's
Read is the shielded agent console and its Write the full tmux shell, which
reaches every account's files on its node.

**owner** and **admin** are built in with everything; an admin may not change
the owner's account or roles. There is no built-in user role: an account
added holds none and may do nothing until it is given one. A space's owner holds
`PROJECT_owner` on it, every space area to write, made when the space is
and moved with it when it changes hands; it is an ordinary role, so cutting
it back (taking File access off it, say) holds for whoever owns the space.

Nobody gives what they do not hold. **Accounts and roles** Write held
through a role of one's own, with no administrator's role, makes and
changes accounts and roles as far as its holder's own areas reach: a role
it writes or gives holds nothing past them, an area held on named
machines counting as held on those and not on every one; a role on a
space is given by somebody who holds its areas there, which is the
space's owner or an administrator; and an account or a role that holds
more than the asker (the owner's, an administrator's and the two built-in
roles among them) is an administrator's to change, remove, sign out or
set a password for. Each refusal names the areas it is about, and the
Users page says it before the press: a role that is not the viewer's to
give is a dead box on its row, with what it holds past theirs and who
gives it on the line under it.

A person may do what their roles give and nothing else: an account on a
space's list with no role there works on nothing. A session does no
more than the person behind it: what its own rules (its space's Agents may
dials, a session's limits) allow and what its account's roles give on the
space, whichever is less, the spaces it reads included, so a session of
somebody who may only read a space can only read it.

An area without Read is not offered (the status carries each area's level,
and the rail does not draw its page), and the server holds the same line: the
Users and Roles reads, an agent's console without Terminal Read (no terminal
at all), the Jobs listing (a person's own spaces' jobs alone) and the
Docker listing (the spaces whose Containers they may read; every space's
is Containers Read held Everywhere). Without Nodes, Install or Configure
Read those reads answer only for the nodes of the person's own spaces, which
a sign-in there needs, and never for another machine; a role holding one of
them on named nodes reaches those.

The **Roles** page lists the roles beside the one picked (the spaces'
owner roles folded into one row at the list's end): its kind, what it is
for, and a Read and a Write per area, with **New role** at the right of the
bar and **Remove** at the foot; owner and admin are built in and read only.
What one account holds (its Everywhere roles, the spaces it is on and its
roles there, and what that adds up to) is picked in its settings on the
Users page. A space's owner who is not an administrator gives people roles
on the spaces they own from a name in that space's People section, and
nothing Everywhere. Every area's gate on the server reads the same roles
(`users.may` through `roles.CAP_AREA`), each asked of the space or the node
the action reaches: a role on one space opens nothing on another, and a
node's services (nginx, the scanners, the model router) are Configure's on
that node. Beside the areas a few things are a person's whoever their roles
say: the owner's account, locking a space (its owner or an administrator),
making an administrator, and joining a space only its members may join.

**Every space has an owner, and an owner can close it to administrators.**
Whoever made a space owns it; one from before there were owners belongs to
AerieOS's owner. Under **People** in the space's settings
AerieOS's owner hands it to another account at once, and the space's own
owner offers it: the offer waits in the other person's bell like an
invitation, and the space changes hands when they accept (and only if the
one who offered still owns it then). Either can make it
**invite only**: then nobody else changes who is on it, so an administrator
can still see it but cannot add themselves, or anybody, on the Users page or
anywhere, and people join by invitation. AerieOS's owner is never kept
out. **Invite** there picks an existing account, user or admin; the
invitation waits in that person's bell with **Accept** and **Decline**, and
accepting puts the space on their list. Whoever invited, the owner, or
AerieOS's owner can **Withdraw** one still waiting. On a space that is
not invite only any administrator may invite too, as they could always add
people. A session has no say in any of it.

Each account works as itself:

- **its own home**: own shell history, own agent logins, own memories. The
  box's own dotfiles are shared into it rather than copied, so the Android
  pairing key, the AVDs and the build caches are not duplicated per person
- **its transcripts and memories in one place whichever machine ran the
  session**: the home's `~/.claude/projects` is a link to the account's own
  directory at `/workspace/.claude/<uid>/projects`, made on this container
  and on every node alike (a node keeps that directory itself and its agent
  mirrors it here), so a
  conversation held on a node is offered here to resume and its memories
  show in the Memories on the space's Overview. A home that already held transcripts has them copied across
  once, the original kept beside the link as `projects.moved-<date>` for
  you to delete. The login itself stays in the home, per machine
- **its own terminals.** A shell session is named for the account, so two
  people opening a terminal on one space do not land in the same one
- **its own open terminals and color scheme**, which follow the account to any
  browser it signs in on rather than living in one browser
- **the owner keeps this container's original home and session names**, so an
  install with one operator is unchanged by any of it

**More than one person can work a space at once, in a working tree each.**
The owner works in the space directory as always; anybody else gets a **git
worktree**: a checkout of their own, on a branch of their own, sharing the
space's one `.git`. That is what makes it safe, and coordination inside one
tree could not have been: `/workspace/<project>` is a single working tree, so
two sessions in it commit each other's half-finished work and delete it with a
`checkout`. Separate trees make that impossible and put the conflicts at the
merge, where git is good at them. A worktree session builds into its own
`dist/`, which the Artifacts view lists apart from the space's, under whose
worktree and branch it is, with Download and View; Install and Push stay with
the space's `dist/`. The dev instance belongs to the space rather than to
the session.

## Chat

**Chat** is the first tab on the dock's line, at the foot of every page, with
its unread count beside it. It lists the
other accounts (a green dot for whoever is here right now) and, under them,
the **space channels**, which are group chats for everybody on a space. A
channel carries what people type into it *and* what the box notices: a
session started, a rebuild, and what each person asked their agent. Three people on
one space not doing the same work twice is the whole point of it.

An admin is shown every space's channel, since they are shown every space,
with the ones they have taken on marked and sorted first. A `user` has the
channels for the spaces they were given. Reading and answering a channel is
not a change to the space, so it follows what you can *see* rather than what
you have taken on.

**Prompts on a shared space are not private**, and the chat says so where
the channel is drawn rather than leaving it to be discovered: what you ask
a session on a space you share goes to the people you share it with.

`aerie work` says who else is in the space and which files two of you have
uncommitted at once. Two answers, and the cheap one is the truthful one: **git**
is exact: a file changed in two trees at once is a collision whatever anybody
intended, and it needs nothing recorded, while a **PreToolUse hook** adds the
finer grain, naming the definition an edit lands in, which is a guess and is
labeled as one. The hook also tells the second session, before its edit, that
somebody else has that file open. A session is an account and a coding agent:
your own Claude and Codex sessions on one space are two, each told of the
other, and every session is named with its agent, "sam (Codex CLI)". It does not refuse it: each session is in its
own worktree, so two people editing one function are making two commits rather
than corrupting one tree, and that is what a merge is for.

Each account signs in to the agents it uses for itself, on each node it
works on, from that node's Installed page (Machines, then Installed, with that
node picked in the header), and People and Profile name the account each agent is signed in as.
Which account that is is the person's own choice: the Users page says when
two AerieOS accounts are on one Anthropic account, since Anthropic's
terms allow one person per Claude account, and nothing is refused for it.

The notebook (roadmap, bugs, analysis) stays shared, because it is about the
space; memories do not, because they are about the person.

## A console without a shell

**An account without Terminal Write on a space has no shell there**, and that
is what makes the rest of its roles mean something: everything else is
enforced by the dashboard, in Python, and a terminal is the way around all
of it. A shell on no space (the workspace's) reaches every space's trees, so
it is Terminal Write held Everywhere. Without one, an agent's session opens
as a **console** instead:
the real interface, rendered by a read-only terminal that takes no keys, with
a box to type a message and a button to end the conversation. The controller
refuses anything else they ask a terminal for, so a read-only window cannot be
pointed at somebody else's session. They see the Containers page and the Library
for their own spaces' nodes: the scoping is on the answer, not just the
picker, so a node none of their spaces builds on is refused rather than
listed. **Rebuild**, and Abort with it, take Spaces Write or Containers
Write on the space: building what you committed and looking at it is the
point of having the space, and Rebuild is also how a stopped instance comes
back; the page already ghosts it until the code has actually moved.

## Your profile

The gear in the header keeps what belongs to this **browser**: the color
scheme (Dark, Light or System, and the schemes) and a time zone of its own
(the person's own, this device's, or any, for a phone abroad), and one
entry, **Profile**, which is also **You** on the rail: the signed-in
account's own page, in sections. **Who you are** holds the account name,
their name and email, the name and email their commits carry (blank means
the ones above) and their time zone, the hours of their quiet windows on the
bell and the times every browser of theirs shows unless it picks its own
(none is the controller's clock); **What you may do** is what their roles
add up to;
**Password** is a change that asks for the current one first;
**Two-factor sign-in** is described below; **Your key store** is the key
the person's agent sign-ins and tokens are sealed under, who holds it (this
AerieOS, their passkey, or a key they keep: *Hold the key yourself*
moves it, *Give the key back* moves it back), the tokens they gave
repositories with the spaces that use them, *Unlock for* with the window
a token stays opened (a quarter of an hour, an hour, eight hours, or while
signed in), *Lock*, and *Purge*; **Uses of your tokens** lists each time
one was opened and for what; **Your coding agents** is each agent with a
sign-in of its own on each node they may sign in on, who it is signed in as
there, with *Sign in*, its link and code drawn under the list while it runs,
and *Sign out*; **Where the bell reaches you** is the places
the bell's rows are sent as well as shown: one block per kind:
a webhook, ntfy, Gotify, Pushover, Telegram, Discord and Slack, each with
Set up (or Add another of that kind), its destinations under it with a
switch each, so more than one kind is on at once and one switched off
keeps its settings; a destination takes what you tick (an ask waiting on
you, what a node or a space needs, a red CI run, an invitation, a file
changed in two places) and a quiet window during which nothing is sent; a
row is sent once and not again while it is unchanged, Test sends a line
to check the way, and a token or address typed is sealed under the install
key. A webhook is sent one JSON object, for a receiver you write yourself:
`format` (1), `title`, `text`, `lines` and `url`, and `rows`, one for each
thing the message is about, with its `kind` (`asks`, `needs`, `ci` and the
other kinds you ticked; `test` for Test), a `key` that stays the same while
that row stands, and its own `title`, `text` and `url`; a key is only ever
added to the object, so route by `kind` and tell rows apart by `key`
rather than by reading the sentences. And **Signed in as you**, last, is
the browsers signed in as this account (a line a browser, named with its
system and the address it came from, this one first, each with **Sign out**,
which ends that one's sign-in) and the devices (a line a device, with when it
last called and **Disconnect**, which signs that one out). A device is a
phone with the app, signed in once with the account's password and its
second factor where it has one, and holding a token of its own, which is
that person's. A password change signs the phones out with the
browsers. A browser's
sign-in is bound to the browser it was made in: its cookie presented from
another is refused, so one copied off a device opens nothing elsewhere. The plugins and MCP servers a person added to each coding agent
are on the Installed page, per agent on each node.

### Two-factor sign-in

An account can add a second factor on Profile's **Two-factor sign-in**:

- **Authenticator app:** **Add** shows a QR code and the secret in words. The
  first code the app shows turns it on.
- **Passkey:** **Add a passkey** makes one in the browser (the device's own,
  or a security key). Each passkey has a name, so it can be told apart in the
  list.

The first factor added comes with ten **recovery codes**, shown once. Each
signs in once, if the app or the passkeys are lost. **Make new ones**
replaces them all.

From then on, after the password, the sign-in page asks for one of these:

- a code from the app;
- a recovery code;
- a passkey, by its button.

**Remember this browser for 30 days** skips that step on that browser; Profile
lists each remembered browser, with **Forget**. Removing a factor or making
new recovery codes asks for a factor first.

The password alone opens nothing for such an account:

- Basic auth with it is refused.
- A companion app's sign-in asks for a code beside the password.
- `aerie` from a dashboard terminal is unaffected: it carries its own token.

Wrong codes are counted per account and per address: after five, each try
waits; after ten in a quarter of an hour, the account or the address is held
for a quarter of an hour. Every sign-in through a factor, every wrong code and
every factor added or removed is in the audit.

Until an account has a factor, the bell carries a standing notice to add one.
It can be put away for the day, not for good.

An administrator can require a second factor of a role, with its box on the
Roles page. An account in such a role without one meets the setup page at its
next sign-in and reaches nothing else until it has added one. Its phone is
held the same way: the app's sign-in is refused, and one signed in before
is answered nothing, until the factor is set up on the dashboard.

An owner who has lost every factor gets back in from a shell on the
controller: `aerie users reset-2fa NAME` removes that account's factors, and its
password signs in alone until one is added again.

Neither a session nor a shell starts for an account with no
name and email for commits, and `aerie git` refuses for it: every space is a
repository, and a shell is where git is typed, and the space's Start agent
and Shell say so until the Profile has them. Blank git fields fall back to the name and email
above and to nothing else; no address is ever made up. A space's
notebook has **Sessions** beside Overview: the account's own conversations
with each agent on that space (Claude, ChatGPT, Copilot, each marked),
newest first with the first thing typed, each with **Resume**, which opens
the Start chooser on that conversation, **Read**, **Edit**, **Download**, and
behind its ⋯ **Make visible**, which lets every session on the space read
it with `aerie transcripts` until **Make private**, and **Delete**, for good (one
still being written by a running session is refused). A session never
deletes or shares one.

**Edit** gives a conversation a **Label**, the name it is listed and picked
by in place of its first words, and a **Note** for whatever is worth
remembering about it; both are yours alone (a conversation you make
visible is read by the others under its label, without its note). **Keep a
copy** keeps the conversation on the controller where its agent's own
cleanup does not reach: a coding agent removes its old conversations by
its own rule, and a kept one is still listed, read and resumed after that,
marked kept. Kept copies are on the spaces' share beside the
conversations, not in a backup of the controller's settings. A session of
yours can say the same with `aerie transcripts label`, `note`, `keep` and
`unkeep`. With more than five conversations, a field over the list finds
one by its label, its note, its first words or its agent. The download is a text file: what
was said on both sides, every command the agent ran and what the command
answered, `aerie roadmap` and its reply included, from the transcript the agent
writes as the session goes (transcripts.py reads the account's own: Claude
Code's `~/.claude/projects`, the one on the share, Codex CLI's
`~/.codex/sessions` and Copilot CLI's `~/.copilot/session-state`). Each line
is stamped in the browser's own zone, the one the page shows times in, so
the log and the page agree; a line headed System is what AerieOS or the
agent put in front of it. An agent's private reasoning is not conversation
and is left out, and another account's file is simply not found. A session
reads the same: `aerie transcripts` lists the account's own conversations on
its space and `aerie transcripts show ID` prints one, and with `aerie -p NAME`
the same on a space its own reads, whose transcript files of the account's
are in the session's view read-only as well; nobody else's are anywhere. The commit identity is per account rather than per space, and
reaches every session and shell that account opens as git's environment,
which outranks whatever a repository has configured, so two people on one
space are two authors.
