# Changelog

## Unreleased

### Added

- Controller settings has Node agents: how a node's agent takes a controller's update. By themselves when idle, as before, or When I press Update agent, for an install that changes its machines only at a time of its choosing. A node's own settings can say otherwise for that node (Agent updates). A node that is behind says on its row whether it updates itself or waits for the press (3bf304e)
- Node agents has One node first: an update the controller sends by itself goes to one node, the one picked there or whichever is idle first, and to the rest once that node has run the new agent for ten minutes. A node that goes back from the build stops the rest until somebody presses Update agent, and a waiting node's row names the node it waits for and the minutes left (6a81b81)

### Fixed

- A test run and aerie node busy say how much CPU time a VM's host is withholding from the node. A node whose host was busy read as quiet, the timing suites failed on it in WebKit alone as well as in a whole run, and the run called that a real failure (f55c28b)
- An NVIDIA driver that the machine's own unattended upgrade moved says it needs a restart. The Library's card and the Installed page said installed and in use, and aerie gpu said there was no driver and to install one, while nothing new could compute on the card: the new libraries on the disk answer only a module of their own version, and the running kernel kept the old one. The driver's card and row now say updated, needs a restart, with both versions, the container toolkit's card says the same wait, and aerie gpu, aerie status and aerie toolchains say it too (6fdb11c)
- A build or a job handed to a node is no longer called lost (lost: the agent restarted without it) when the node's agent happened to check in while the job was on its way to it; the agent went on to run a job the page said had failed (56ebea1)
- On a node's page, what its agent bar says when the node is behind has a line of its own, so its buttons stay on one line at a desk where the last used to stand alone under the rest. (bf74200)
- A container whose compose file has gone from its space's tree can be stopped and removed again: both failed with 'stopping it failed: empty compose file' and the container stayed on Containers for good. (9e022df)

## 0.9.0-dev.8212: 2027-01-01

### Fixed

- A dialog that will not go on says why in a line above its buttons. On a window too short for the whole dialog the line was drawn under the buttons until you scrolled to it: the first repository's dialog at 900 pixels tall showed half of it. Every dialog with such a line now brings it into view (c3386be)
- New pressed in two browsers of one account at the same moment starts two sessions. Both used to name the same slot and open one session between them, and a New just after a session had ended by itself passed over the slot it left: the controller now says which slot a New or a Resume takes, from the page and from the phone app (d39d55d)
- A color scheme picked on one device is not put back to the old one by another browser: a browser that last held another account's choice could read the account's scheme from a moment before the pick and save that older one over it (8e0937c)
- A coding agent's session that has been open more than twelve hours is told what it should be again: that the controller updated, a house rule's text when it edits a file the rule covers, and what somebody else changed in the notebook. Its prompts reach the space's feed and its turns' ends reach the controller too. All of these stopped, with nothing said, twelve hours after a session started (9db087d)

## 0.9.0-dev.8193: 2026-12-31

### Fixed

- A request a session put on the bell reaches a dashboard page that was open before it was made, without a reload: a page that had been asleep (a phone's) could miss one that arrived as another ended. An Approve whose request did not reach the controller leaves the request on the page to answer, and an approved command that could not be started tells the session why, where it was told nobody had answered (2d22e3f)
- A browser tab's title and icon count only the requests waiting on your own account. A member's tab counted an administrator's too (897e4fb)
- A bug, a roadmap item or a rule a session adds says which coding agent's session it was: one a Gemini or Codex session filed read as Claude's. The briefing of a session of an agent other than Claude opens with the line that says which agent it is; the line was never added (9e7ff9f)
- Right after the controller restarts, the Containers page could show a container as updating, queued, with Abort, for an update that had ended long before: it drew its last answer as if it were new. What it shows while it reads again carries no job, and says it is as last seen when it is more than a minute old (48aa8e5)
- On a node's page, a path or a number typed while a Save was still on its way was dropped when the save answered, with Save disabled over it. What is typed meanwhile now stays typed and unsaved (84b831a)
- On a node's page, Save could be pressed a second time while it was still saving, once something was typed. It now stays disabled, with its ring, until the save has answered (570b431)
- On a node's page, a store saved while a mount's Save was still on its way (or a mount while the stores' Save was) could be undone by the other with nothing said, and the store's question did not know of the new mount. The second write now waits for the first. (a868022)
- On a bare-metal install, a start that could not take its port left the next start held, saying the last shutdown was not clean, though nothing had run. A start that never came up is no longer counted. (7ebb724)
- A space made at the moment the page read the list of spaces could lose its repository: the space was listed empty under a numbered name, and its folder stayed in the workspace out of sight. The same could happen to one put back from the trash. A new space now keeps its repository whenever it is made. (b106f7e)
- Every cloned space left an empty folder beside it in the workspace, named after it with a number and holding only a marker. None is made now; one already there can be deleted. (75d691d)
- The Start dialog was drawn again whole each time its node's cpu and memory figures moved: a pulldown open in it shut by itself, and a press on New or Resume at that moment did nothing. It is now brought up to date where it is. (dd0df59)
- On the Sessions page, a press on a row's Open or End did nothing when another session started or ended at that moment. Each row is now kept as its own. (7d4026f)
- A rule being typed in a space's Overview lost its field, and the keys typed next, each time a session filed a bug or changed the roadmap. The view is now brought up to date where it is. (57ca668)
- In a notebook's Bugs view, a press on a button of an open bug did nothing when another session filed or closed a bug at that moment. (ca18498)
- In a notebook's Roadmap view, a press on a row's button did nothing when another session added an item or ticked a step at that moment. (f742ef1)
- A press on Show more at the foot of a long list did nothing when the list was drawn again at that moment. (d3fd280)
- A space whose repository keeps no VERSION file waited half a second on every read of its version (a bug filed, a container built, a release planned, the version shown), and one with no repository a second and a half. Neither waits now. (3870628)
- A container's row no longer reads partly up, 1 of 2, for a moment as its update ends: the container that stands aside while another is made in its place is not counted as a part. (ea74788)
- A new space with no commit yet files a bug and shows its version at once: each read of its history waited half a second to fail again, two seconds for a bug and four for the version. (512bf46, 7820ab3)
- The Spaces tour's ring stands around the part of a card's back it is about on a slow machine too: it was drawn a moment after the card began to turn, whether or not the turn had ended, and could stand narrower than the part and beside it. (73dc3b9)
- A space's settings opened again right after a Save show what was saved: the bar says Saving until the page holds it, where on a slow controller the old value came back and the next Save was refused as changed by someone else (8280cf0)
- What a press changed shows on a page still on its first read: a tool pack or an app added in the Library gets its card, where on a slow controller the page could go on showing the moment before the press until something else read it again (709b4cd)
- A running session keeps its conversation when its terminal is opened again: after the page was loaded again, or the tab opened on a second device, the session's row held no conversation and Resume offered the one it was in, until its next prompt. (bfbfe86)

## 0.9.0-dev.8114: 2026-12-29

### Changed

- A node's nginx page lists its own hostnames alone, as it does its routes and certificates. It was one list for every node. A name may be on two nodes' lists, and adding one says where else it is routed (863edfd)

### Fixed

- A coding agent that asks at its own keyboard and tells no hook of it is on the bell as asking you, where its catalog entry says how its terminal's title shows it (b68bae6)
- A terminal popped out into its own window, and the phone app's terminal, take the size, cursor and colors saved under Profile, Your terminal, and follow one saved or a scheme switched while they are open. They were one size on one dark ground (c4724f9)
- Running a node's enroll script again without --session-user could make somebody's own account on that machine, one called builder, the account sessions run as, where the first run had left it alone. A run again keeps the account the node has, and gives the sessions back theirs where an earlier one had taken it (e8608d9)
- A bare-metal install on a machine that has an account called builder ended as done and could run no session: it takes the next free name now. One installed so is mended by its installer run again with --install --session-user and a free name, and its spaces' cards say so (e8608d9)
- A shell's greeting no longer says to type claude, which an install may not have (030117e)
- A container whose compose file binds ${AERIE_DEV_DATA}/... kept its data at the root of its machine's disk (/kept for ${AERIE_DEV_DATA}/kept) wherever that machine runs an SSH server: outside its data folder, in no backup, and left behind by a move. It is bound where it belongs now, and the next Up or Rebuild copies what such a container has into its folder first, leaving the original (4cc746d)
- A coding agent other than Claude Code whose hooks had stopped running worked on without AerieOS's guards, and nothing said so: after two turns with nothing heard from them it is on the bell (5558d78)
- A turn stopped with Escape left Codex or Gemini reading as working until its next prompt, and an agent stopped at its own question or its account's limit read so too. Each reads as waiting once its screen has been still for forty seconds (5558d78)
- A machine that reaches the controller and cannot be reached back, as a VM on its host's own network, read as ready for sessions that could never open there. Its Sessions section says so now, with where the controller tried and what it met (8312d5e)
- aerie version follow does every repository's part at once: one that waited for an Approve on the bell held the others for up to fifteen minutes (5f09416)
- aerie rules add NAME "..." --files a b kept a as the files and put b into the rule's own words. A list without its quotes is refused, with how to write it (d5cab5a)
- A finding's message on the Analysis page showed a link as it is written in Markdown, brackets and address: it is a link (c8cc886)
- After Remove on the Scanners page, the Analysis page went on listing what that node had found until it was loaded again (86eae1d)
- Remove on an Installed row asked whether to Uninstall, and taking a pack of your own off said it left the catalog, where it never was. An install's notice names the tool once, by its name and not its id (4813c5d)
- aerie toolchains install typed at a node, in the shell of the account its sessions run as, put the toolchain into that account's home, where nothing used it. It goes into the node's own store, and a shell that does not know the store or may not write it is refused (ad5b539)
- On a machine enrolled since its toolchains have a folder of their own, a login as the account its sessions run as found no aerie until its storage was changed once (fbcb0ea)
- For up to ten minutes after AerieOS was updated, a press that needed something new of a machine could be refused with "update its agent" though its agent was the newest (d5befe7)
- Uninstalling a node left an account AerieOS had made there where its sessions had since moved to another, and the next enrollment took a new name beside it (ccd664d)
- A VM just made read as made while it booted, and starting it failed with Domain is already active: it reads as starting, and a start of one that runs is done (f2c0640)
- Enrolling a machine that already runs containers restarted its Docker twice without a word, and one with no restart policy stayed down. It is restarted once, said first, and what did not come back by itself is started again (e30c140)
- Enrolling a machine took an address its owner had set for published ports out of Docker's settings (ip in daemon.json), so containers made after it were reachable on every address. It stays as it is (e30c140)
- Uninstalling a node ended the processes of any container on that machine whose image runs under the same user number as one of AerieOS's accounts, the Workshop's own container among them. Containers are left running (b0d6abf)
- Uninstalling a node with its doors left the nginx container running, though it said that goes (b0d6abf)
- A machine read as away for up to a quarter of a minute after its agent started or was updated, while each of its tools was asked its version. It is back at once, and the tools are read after (a97ff84)
- A machine's log left open in the dock queued a job on that machine every ten seconds, whether or not anybody was looking. It is read only while its tab is on screen (c5b15aa)
- A toolchain, a pack or an agent installed, updated or removed on a node read as running long after its log had ended, over a minute on a busy machine or one just started: the machine read everything about itself again, twice, before the job could end. It reads its toolchain store alone, and the rest after (cb27d02)
- A card under the Library's Updates chip left it the moment its update was pressed, while the update still ran, and the page went back to All. It stays there until its update has ended (67e0c95)
- A container left the Containers page's Updates chip the moment its Update was pressed, where the update writes the newer image into its file first (one made from an app, nginx, another of AerieOS's own): with one due, the chip went with it and the page showed every container. Its row stays there until the update has ended (6169ca6)
- A machine with more than forty toolchains, packs and agents installed showed no version for those past the fortieth. Two hundred are kept (1ee1bee)
- A machine holding only tools such as the Kubernetes ones said "no toolchains yet" under its charts. It names what its store holds (1d9e4d5)
- After Gemini's update to Antigravity CLI 1.6.4, an account signed in before could not start a Gemini session: "This account is not signed in to Gemini", with the sign-in still there. The program reads its sign-in only beside a marker file earlier versions did not always write. A pack can name such files and AerieOS makes them before the program is asked or run; Gemini's entry in the catalog names its marker (1df9605)
- Sign in on an agent's page did nothing where the agent's own program no longer took the sign-in kept on the node: the page said "Signed in: reading the account" and stayed there, with no Sign in or Sign out. The sign-in is run again (1df9605)
- A machine that keeps a copy of a space could write into that space's .git on the controller under another name, through a link in the tree, and git runs the hooks and settings it finds there. Nothing is written into .git by another name, and no link is made that leads there (e65af01)
- Restoring a space from a snapshot could put back a link that led out of the space, where a folder on the way to it was itself a link upward. It is refused (73e0cda)
- An agent's sign-in could stay on "Signed in: reading the account", with no Sign in or Sign out, until the controller was restarted: where the agent's own program later refused the sign-in, or it was taken off in a terminal. The row says which, and offers Sign in (719a4f4)
- Sign out of an agent was offered while your only session of it on that machine was a second one of its space, and the press was refused. It is dead there, and the row says which space (719a4f4)
- On a machine that seals sign-ins, signing out of Copilot from the dashboard with no session of yours open there left its page saying signed in (719a4f4)
- Terminals opened at the same moment on one machine, as a page that comes back opens every tab it had, could fail to open or lose their space's grant. Each opens (13b1473)
- Moving a controller dropped a secret whose value holds a single quote, while saying it had placed it: the new controller left that line out at its start (425a563)
- A person with Configure on one machine could start and stop AerieOS's own containers there and was refused their logs, their shell and Rebuild, Update, Edit and Remove. Each asks Configure on the machine the container is on (c48953a)
- The phone app's sign-in was accepted for an account whose role requires a second factor it has not set up, and every read after it was refused. The sign-in is refused, saying to set the factor up on the dashboard first (b674b33)
- A new install whose very first start was cut short could be left without part of its database for good. The next start finishes it (6cb05fd)

### Upgrading

- A container whose data was kept at the root of its machine's disk (its compose file binds ${AERIE_DEV_DATA}/..., on a machine that runs an SSH server) is stopped at its next Up or Rebuild while that data is copied into its own folder, which needs the room for a second copy. The first folder is left for you to remove. Where it was one of the machine's own folders (/home, /srv and the like) the job stops and says what to copy by hand (4cc746d)
- Your hostnames go to the nodes whose routes use them. One no route uses goes to every node whose nginx holds a route or a certificate: delete it where it is not wanted (863edfd)
- On a machine enrolled before this version, an address you had set for published ports in /etc/docker/daemon.json (ip, or a bridge's host_binding_ipv4) is not put back by the update: set it again and restart Docker, or tick Published ports stay on this node on its page (e30c140)

## 0.9.0-dev.8042: 2026-12-27

### Added

- A rule's check can be held to its files: one that begins touched: is run by aerie tests preflight only when the change touches the rule's files, so a slow check is paid by the changes it is about (aerie rules add NAME ... --files GLOBS --check "touched: CMD") (affc602)
- A phone can paste into a terminal: hold a word, and the bar that opens has Paste beside Copy and Done. Where the browser does not hand over the clipboard, a field takes the text instead (e12ad1c)

### Changed

- The bell shows how many things need you, and nothing else: gold while something waits on your answer, red while something is broken, no number for an update that waits. It opens on Needs you, To do and Recent, and stays open after an answer while another waits (4aa5d15)
- The Notifications page's history is written by AerieOS itself, with the page open or not: what broke and when it was over, each request and who answered it, how a job you started ended, and what you dismissed, with Show again for that one alone. It reads by day, can be searched, and each entry leads to what it is about. What a page says about a press (Copied, saved) is no longer on it (4aa5d15)
- Text selected in a terminal is copied as you let go: a drag, a double click on a word or a triple click on a line at a desk. The view stays where it is, scrolled back or not, and the highlight stays until you click (e12ad1c)
- The phone app shows the certificate's key and asks before it first sends your password to a dashboard on its own certificate; your Profile page shows the same key, under Signed in as you. It took any certificate in silence before, and a changed one at the next sign-in: another key is now said to be another (a4bc10b)
- The phone app's Machines page has Pause new work and Take work again, in the dashboard's words, and a paused machine reads paused (79a757b)

### Fixed

- aerie tests preflight judged an edit made while it ran: the unit tier read the tree at the gate's start and lint, voice and spelling at its end. A gate now copies the tree once as it starts and runs everything from that copy (affc602)
- At a desk, text dragged over in a terminal that was scrolled back lost its highlight uncopied, and the terminal jumped to its end (e12ad1c)
- The keys over a terminal (Esc, the arrows, PgUp and PgDn) did nothing for a coding agent's session that was scrolled back, and on a phone the first press after holding a word was lost (e12ad1c)
- The keys over a coding agent's terminal had Shift+Tab and no Tab, so an agent's page of choices could not be gone round from them (49cce4e)
- In Firefox on a phone, a button pressed twice quickly stayed drawn as pressed until the next touch, on every page (49cce4e)
- A coding agent's sign-in that was read, or a machine that was copied, stood on the bell under Earlier with no red, among the updates: each is under Needs you now (4aa5d15)
- A coding agent waiting on its own question was on the bell and not on the Notifications page (4aa5d15)
- On the Notifications page, Clear with Failures picked emptied the whole history (4aa5d15)
- A message sent to ntfy, a webhook or a chat had no words for a failing disk, a node short of room and eight other kinds of row (467f9a1)
- A rebuild that nobody answered told its session that Approve on the bell would still start it: the request is over after fifteen minutes, and it says so (1fbd19c)
- aerie tests run ended a run where everything passed with an error and an exit of 1 (4b9601c)
- Leaving a space's Settings asked to throw away settings being edited when nothing had been changed, wherever a list there was saved in another order than it is shown or named something that is gone. It asks only for what you changed, and names it (5bd62af)
- Saving a space's Reads or Coding agents dropped, with nothing said, a space or an agent on the list that was not there to show (5bd62af)
- A terminal whose Colors are the dashboard's scheme kept the last theme's colors when you picked another, and changing anything else on Your terminal then saved them as your own, so that it followed no theme again. It follows on the press, and in light mode its selection and pale colors can be read. If yours is stuck, Reset to the preset on Your terminal and Save (7c0398b)
- aerie map state counted a parameter's default as an assignment to the page variable of the same name (0c060f9)
- A terminal's Links list held only the newest links: it now holds those on the lines you have scrolled back to (e12ad1c)
- Closing a VM's screen asked to end a session and said that anything running in it is terminated. It only ever closed the picture: a screen, a VM's console and a log now close on the press, and a shell in a container or a pod says that what you started in it ends and the container or the pod goes on (2321cec)
- Editing a wiki page while somebody else saved it could write over theirs with nothing said, and the choice of Use mine or Keep theirs went away by itself after a few seconds. The choice stays until you make it, and only Use mine writes over a newer page (02413b7)
- The first session opened within half a minute of signing in to a coding agent on its page was refused, saying that the sign-in was kept sealed (ef87de1)
- An account given Accounts and roles Write through a role of its own could set the password of a space's owner, or of anybody holding more than it on one space, and sign in as them; and it could sign out an owner's or an administrator's devices (1dae3f8)
- Schedules Write given through a role of its own let its holder run, change or remove any space's schedule, and remove or write over one that runs as root (e80350c)
- A session could have a container read files out of AerieOS's own stores on its node, through its compose file's env_file, build, secrets or configs, with nobody asked (ef4ce6e)
- A container's missing folders were made on its node through a link put in their place at the last moment, outside the space's own files (e79033f)
- On a machine that is the controller too, a session could have git on the controller write, remove or read files outside its repository through a link in its .git folder (6ab1241)
- A session given worktrees could edit another repository's own folder in its space, which is its owner's checkout, and a coding agent other than Claude could edit the house rules' record (1123d03)
- An account that must set up two-factor sign-in could change the rest of its Profile first, the password its network shares take among it (fd16a45)
- Each two-factor sign-in over FTP counted as one wrong password against the account, however right it was (49226f0)
- A coding agent that keeps its sign-in in two files left the second one readable on its node, and there after a sign-out (3d086b9)
- In a space of several repositories, a house rule of the same name in two of them was told to a session for the first alone (d89cb0b)
- A build that a coding agent ran in the background could be refused as one in the foreground, where the agent sends its arguments as text (de2fdc7)
- A Gemini conversation showed each tool call as raw data: it shows the command, the file or the search (7de3196)
- An array moved here whose second parity was unassigned read as degraded and could not be taken over (130ea01)
- aerie version and aerie changelog waited for the whole tree to be sent back to the node before they answered a look, a minute and more on a busy one (3ab2d8f)
- A session in a space of several repositories carried the repository's number in its name, not the space's (0824f69)
- aerie -p SPACE roadmap refs was refused on a space this one only reads (7f8f151)
- aerie tests preflight ran a rule's check on its copy of the tree, and an aerie command inside that check read the live one (69c2846)
- On AerieOS's own source, aerie lint judged the tree by the installed release's lists (8c02cbb)
- A saved configuration could ask for two gigabytes of memory to be opened, on a first run before anybody has signed in: it may ask for 256 MB (e12d6ac)
- A container's image sent twice at once from its build node was written into one file (a956319)
- Whether a node's VMs may reach its LAN is set from the VMs page by whoever may change that node: only an administrator was shown it (61d2eec)
- A link in a pack's terms, a draft or a signed release is a web address or no link (61d2eec)
- A space made with no starting version, or a repository whose branches git had packed, was no git repository on its node: git said so, and a coding agent could not commit. A copy that is already there is put right (775436d)
- The phone app: a session's terminal opens on Android 8 and 9 where the dashboard has its own certificate (1f3f9d4)
- The phone app shows each of your sessions on a space, a second one of the same coding agent as Claude 2, and Restart goes on with the conversation that session is in (9cbefb9)
- The phone app: pressing a notification closed the terminal that was open, and lost the way back (4d0383e)
- The phone app: a notification from a dashboard other than the one in front opened its screen on the wrong one (1f6a9ff)
- The phone app: with two of your sessions running on a space, only the first was told when it was free. Each has a notification of its own, which names it (b2e779d)
- The phone app: Approve, Deny and End pressed in a notification could be lost where the dashboard was slow to answer. It says that there is no answer yet, and then how it went (4cbd9eb)
- The phone app: switching to another dashboard kept the Machines tab and the coding agents of the one before (a9292dd)
- The phone app: a coding agent that runs on the space's model router is offered the router's models, and Start no longer asks for a model or an effort where there is one answer (7a0d5d4)
- The phone app: typing the pairing code into the notification could end the app where the node was slow to answer (e752e50)
- The phone app: a pairing code went to whichever dashboard was in front, and was taken on a locked phone (65b1c67)
- The phone app: a machine whose agent has gone quiet read as online: it reads not answering, as on the dashboard, and one that answers reads online (327d172)
- The phone app: on a narrow phone, a machine's buttons were cut off its row (8e0d9db)
- The phone app: the notification that a dashboard no longer accepts your sign-in opened Home: it opens More, where you sign in again (32415dd)
- The first run's restore and move pages were sent without the rule that holds a page to its own scripts, which the first page and the sign-in carry (0a62dc4)
- A page's tabs could be cut under a scroll arrow though they fit, after the window had been a phone's width (abb50c2)
- The Files page said [object Object] in its places and its path until its first read answered (bf193c8)
- A space made with New space on the Spaces page was on no node, though the install had exactly one, and its card said to go and pick it: it takes the only node there is (f741a8b)

### Upgrading

- Nothing to do. The pop-ups kept on the Notifications page so far (Copied, saved and the like) are taken off it; answers to requests, jobs and AerieOS's own lines stay (4aa5d15)
- A session given worktrees is refused an edit in its space's other repositories' own folders, where it was let through before: it edits its own tree of each (aerie work names them) (1123d03)
- Running, changing or removing a space's schedule from the Schedules page needs Containers Write on that space beside Schedules Write (e80350c)
- A container whose compose file reads out of one of AerieOS's own stores (env_file, build, secrets or configs) asks a person once at its next build by a session (ef4ce6e)

## 0.9.0-dev.7955: 2026-12-26

### Changed

- Lines that named Claude where any coding agent is meant say an agent or a session: aerie brief's line for a brief that waits, and six lines of the phone app (7b66472)

### Fixed

- In a space of several repositories, a session that was not its owner's first (another coding agent, a second session of one, another person's) had every repository but the first as an empty folder: git said every file was deleted, and a commit made there took them all off that branch. Every tree of a session is laid out when it starts now; one left empty by an earlier build fills at its session's next start (73744f3)
- A session's push could go out with nothing of it read: written with its source as anything but a branch's name, or after the tree's own note of where the remote stood was moved, it passed both the hold for lines that look like secrets and a space's Change CI workflow files set to off. What a push adds is now worked out from what the remote itself says it holds, a push that cannot be read is refused, a line added and removed inside one push is still seen, and an approved push is of the commits that were shown (23d0ea0)
- A model picked for Any model in a space's Start was not kept: the next look showed the default again and the session ran on it (3cb30b0)
- A session working in a worktree had its edits in another repository of its space filed under the wrong one: that repository's house rules for the file were not said, and two sessions with one file open were not told (a5c858f)
- A session given worktrees (every session but a space's owner's first) was told the repositories' own folders were its trees and nothing of its own, so it worked in the owner's. Its briefing now ends with where its own trees are (b61601f)
- On a node, a coding agent's conversation that belonged to one space could be carried on by another space's session, where nothing of the first is: the refusal for it never fired, because what one session noted was gone with it. A resumed conversation was also given its whole briefing again at every start. What a session notes for the next is kept now (111283d)
- An account given Accounts and roles Write through a role of its own, with no administrator's role, could take more than it held: attach an Everywhere role to itself, turn a permission on one machine into every machine, give itself any role on a space it was on, set the password of an account that held more, or take the second-factor rule off the administrators' role. Each is refused now, with the reason. A role on a space is given by somebody who holds its permissions there: the space's owner or an administrator (4209578)
- On the Files page, a thing deleted from a share or a pool could be moved to a folder outside it, where somebody who could write the top of that share had left a link at the trash folder's name. The trash is the root's own folder always (f53faa7)
- On the appliance, the message shown when the data partition does not mount at start pointed at a feature by an internal number and at Safe mode, which needs that partition too. It says what to do: check the partition from another system (9b997d9)
- A session could switch one of your global rules off for its own space by adding a rule that takes its place, with nobody asked where Add rules was auto: a command the global rule refused then ran. A session's rule that takes a global rule's place now waits for your approval whatever that dial says, and the note says which rule would stop applying (e402dae)
- Schedules Write given through a role of its own, with no administrator's role, let its holder schedule and run a script as root on a sandbox node, and as a job on any node. A schedule that runs as root is an administrator's to save or run, and anybody else's runs on a node they hold Jobs Write on (ea0a8dd)
- An approval request kept its number only until the controller restarted, so a notification still on a phone from before a restart could approve a different, newer request with the same number. A number is given once now, and the app's answer names the request it was shown (ea0a8dd)
- The Android app sent an answer from the lock screen on Android 8 to 11, and on every version for the note of a session's held changes. It answers nothing while the phone is locked: it says to unlock it and keeps the note. A tool's install, a schedule and a deploy were each titled The phone on a node in the app, and a VM's and a deploy's request had no words on the dashboard's bell: each says what it is (ea0a8dd)
- On an install reached over plain http, a page of another site could sign your browser into somebody else's account on the dashboard, or out of yours. A sign-in and a sign-out are taken from the dashboard's own page there too, as every other change already was (8acaeeb)
- A very large paste into a terminal could lose everything after its first part, and an account that may open a terminal, a log or a VM's screen could make the controller or a node hold an unbounded amount of memory through one connection. A message arrives whole now, and a single one is at most 16 MB (b190483)
- A machine's Advanced actions stand in one order (pause, the locks, upkeep, then Un-enroll); a paused node reads paused, not draining, in a space's settings and in the node picker of the Containers dialogs; a wiki or Help link whose address holds underscores or asterisks (a file named __init__.py) leads where it says (9cc53fc)
- A session on a space that reads another space could write to it: with an output flag first, its request to add a roadmap item, a bug or a house rule there, to move its version or to write its changelog was taken for a read. A space that is only read is only read now, whatever the words in front (cb23c62)
- On a node, the agent wrote two small files in folders a job's account controls by following whatever link was left there; it no longer does (bb40a75)
- A refusal on the Users and Roles pages named a space by an internal key (hello-2 for a space shown as hello) and a role's permissions by internal words; each is named as the page shows it (2a4f5c8)
- A session's note of a file it edits in another repository of its space was kept under the session's own repository: aerie work listed it there, the file of that name in its own repository read as open in two sessions, and a session started on the other repository was not told (e956d1c)
- aerie work listed a worktree that had been removed and set aside as one still being worked in, with its files as open in two trees (378661a)
- A session's token was written to its node's journal and auth.log each time a terminal opened there (it was a word of a command that sudo logs), and the node's log on its page showed those lines; the token reaches the terminal off the command line now, and a token in a node's log or a job's is said and not shown (1fb1e30)
- One person's two sessions of a coding agent on a space were named Claude: NAME 1 and Claude: NAME 2 in the tab strip and on the Sessions page, where the space's card calls them Claude and Claude 2 (cdfd60d)
- A notice of a node's waiting security updates, or of the restart they need, pointed at This controller whichever machine it was about, and several lines still sent a person to Advanced for Reboot, which is under Restart and shut down (4e958c8)
- aerie roadmap add --from left out an item's done steps and whether it was parked, so one moved between notebooks came back with every step open (24f24b8)
- aerie build and aerie test failed with the shell's own Syntax error where the space's command ended in a subshell or a compound command; the command runs as it is written, and one that cannot take the words typed after the verb is said by its space and its setting (7e8728c)
- A space's git access could be lost if the controller stopped at the wrong moment: its credential file was cut to nothing before it was written again (f9d87a3)
- Four fields that take a sentence (what a release's file is for, a split roadmap item's title, a changelog's first line, an app's one line) were one-line inputs that showed about thirty characters of it on a phone; each wraps and grows now (58baebe)
- The Users page offered an account that manages accounts every role's box and refused at Save the ones it may not give; a role that is not the viewer's to give is a dead box now, with what it holds and who gives it on the line under its row (cf137c4)
- A folder of a space's tree that a session had made a link into its node's own system, or into another space's files, was bound into the space's container with nobody asked: the controller never has such a link to look at. The node now follows every path a compose file binds or reads before it builds or starts anything, stops at a link nobody has said yes to, and the container's row lists it for a person (fe054e2)
- A session's token stood for a moment in the command line of the tmux client that made its terminal on a node, where a job on that node could read it; it is no longer among those words (15c784f)
- Codex, Copilot, Grok and Gemini ran a tool call with no gate when AerieOS's hook program was gone from under a running session (a bundle moved, a store unmounted); each is refused now with the reason, as Claude Code and OpenCode were (214e4d7)
- A startup hook was checked against its approval and then run by its name, so a file changed between the two could run unapproved, as root for a root hook; a start now runs a copy of what was approved, kept where only root writes (64489b5)
- A container a session built could bind its node's toolchain store, its caches or another container's data with nobody asked, where the node keeps those outside its system folders (under a data share): a bind of one of AerieOS's own stores is listed for a person now, as a system folder is (16a7913)
- A tab that opened a running agent's session on a node whose tools were damaged was told the session's name was invalid; it says the tools are gone or damaged, and that an open session goes on (1e50404)
- One account's sessions in two spaces could reach each other's terminals on a node: from a session of one space, a line could be written to the same person's terminal in another space, and what was typed there read. A session's view has terminals of its own now, and no other terminal of the node is in it (db938c3)
- A Gemini session on a space of several repositories ran its commands in another repository's tree (its CLI takes the first of its folders by name). Gemini's pack in the catalog now gives it the session's own tree alone, which an install takes with the catalog's next refresh: Gemini asks before it reads or runs anything in the space's other repositories (82e676e)

### Upgrading

- A node's journal and auth.log may hold session tokens from terminals opened before this release. One is dead once its account's last session on that space has ended; ending the sessions still running there, or changing the account's password, ends the rest (1fb1e30)
- A container whose compose file binds or reads a path through a link that leads into its node's own system or another space's files, where the link was made by an account other than root, stops at its next build or start until a person presses Build or Rebuild on its row, where the link is now listed. A link only root made is not asked about (fe054e2)
- A startup hook of your own in config/startup.d runs from a copy the start makes of it: one that finds other files by its own location (dirname of itself) must name the folder instead (64489b5)
- A container whose compose file binds one of AerieOS's own stores on its node (the toolchain store, a cache, another container's data folder) asks a person once at its next build by a session, and names it in the dialog of Build or Rebuild on its row (16a7913)
- Inside a session on a node, the session's own terminal has no name: tty says it is not one and a script that asks for its name (GPG_TTY set from tty) gets none, where /dev/tty is that terminal as ever. Terminals a session makes itself (tmux, script, ssh) are named as before (db938c3)

## 0.9.0-dev.7862: 2026-12-25

- AerieOS is settling toward a stable 0.9.0, and from this release on a release carries only what has been tested through real use. That is why this one removes more than it adds: each feature under Removed was taken out because it has not been proven whole yet, not because it is abandoned, and each comes back in a later release once it has been tested further. Every removal says under its own line what happens to what you had set up. (a32791b)

### Fixed

- The dashboard's status read asked git about every space in use on each poll, which could add seconds to every page's refresh on a controller with many spaces; it now asks only when a space's branch or remotes change (0656697)
- Pressing New twice in a row for the same agent on a space, or Resume right after New, could start the second session in the slot the first had just taken; the page now counts a slot it just started as taken until the session shows (3c0d2c2)
- A deploy of plain manifests in deploy/k8s applies them; the list AerieOS wrote beside them named itself among them, and kubectl refused every such deploy (2297ab4)
- A session reaches a VM made in another repository of its own space, where aerie vm ssh said there was no route to it (fbd7135)
- A link to a git host that fails says why in the repository's Settings, where Link was pressed, and says what it is doing while it runs; the reason was shown only on the Spaces list (c85e981)
- A node's switch that lets its VMs reach the LAN works: the node's agent left it out of what it kept from the controller, so a VM never reached the LAN whatever the page said. The tick is staged and the row has Save and Revert, where it wrote on the click (ef227ec)
- Linking a repository to a git host with an access token works, and so does a clone by one: git was handed nothing to sign in with and the link stopped at 'could not read Username' (b80239e)
- A machine whose own sign-in account is called builder, as a VM AerieOS makes and many a cloud image have, becomes a node that runs sessions: the installer takes the next free name for the session account and says so, where the node enrolled with none and every coding agent's install was refused (d7b4367)
- Signing in to a coding agent on a node no longer makes the node read as having no coding agent, where the space's card said Install and no session could start until another job ran there (edd7990)
- On a repository's settings, what the space's VMs may hold is shown as the space's with a press to its settings; numbers typed there were saved nowhere, and nothing said so (4624a5c)
- Grok's first session on a new node no longer stops at 'Do you trust the contents of this directory?' with AerieOS's guards not yet running: the folder a session works in is trusted before it starts, as it is for the other agents (0b187ce)
- ChatGPT (Codex) on a new node can start its sandbox: installing it installs bubblewrap, where every command asked to run outside the sandbox (0b187ce)
- On Ubuntu 24.04 a coding agent's own sandbox can start: the node's agent gives bubblewrap the AppArmor profile that newer Ubuntu releases ship, where that system held it back and ChatGPT (Codex) asked to run every command outside its sandbox (6a2c91e)
- A space's settings show what its VMs may hold whatever its Make VMs setting says; at Deny the limit was hidden, so one that a repository of the space was held to could not be raised (19c3c73)
- A session in a space of several repositories is told each repository's own Agents may settings where they differ; it was told one repository's as the whole space's, and could say a thing was refused that another repository allowed (926c9ac)
- Make VMs, Deploy to Kubernetes, Manage Discord and what a space's VMs may hold are kept when they are the only thing changed on a space; such a change was lost on save and read as the default again (3c6e3a2)
- First run's Make it on a machine installed with its own system (not the AerieOS image) installs the storage tools first and then makes the pool; it was refused after the erase was confirmed, naming a Features section on another page, in a message that was gone in seconds (2c9352f)
- First run's shares, exported on a machine installed with its own system, install Samba first in the same press and say so; the press was refused in a message that was gone in seconds and made nothing (11f79a4)
- A share password made when you sign in reaches the machine serving the shares at once; it waited up to ten minutes, and the share refused your password meanwhile (09c8d59)
- An NFS client's own user can open a share's folder; only the client's root could, since the folder is the shares' own account's and the export mapped root alone to it (929a7a8)
- Removing AerieOS from a machine stops serving the shares it made, their folders kept; they were left served under accounts the removal deleted, and an install there again showed them as done (f1597d1)
- A pool on the Storage page shows what it can hold, its parity and copies left out; a raidz1 of three 15 GB disks read 44.5 GB where 28.7 GB can hold files (f8d1b27)
- First run's line over Finish names only the steps still open; with the pool made it said steps 2 to 3 could wait (0eb283e)
- The ⋯ on a row of the Storage page and on a VM opens its menu; it opened nothing, so a snapshot's Roll back and Delete, a pool's Export and Destroy and a VM's Restart, Force stop and Remove could not be reached (003af0b)
- A saved configuration restored onto the machine it came from (after a reinstall, or onto a new stick in the same machine) brings the machine back as it was: its own node answers again under the restored key, as the same node, and its shares are served again; the machine could not reach its own controller, showed as two nodes, and served no shares; a machine already restored keeps one record of itself again at its next check-in (738185a, e3cfa5b, 188a4b7, 282bfa8)
- A fresh install's first page leads where its links say; Restoring a saved configuration and Land it now each opened the same first page again, so neither a backup nor a move could be brought onto a new install (0d14fa9)
- A backup password applied turns Back up now on at once; it stayed off, and the copies said no password was set, until the page was opened again (37e0369)
- A container builds and runs on an install on its own machine; every Build there failed, refused, so no app from the Library and no space's container could be brought up, and the folders made for an app were not the account it runs as, so it could not write its own settings (fa72c17, e6df94f, 7937ab1, 38bd569)
- A container that keeps restarting says so on its Docker row; it read stopped (2ba9533)
- Open on a container goes to its page: an app's own port, else the first port over TCP; it could open a UDP port, such as Syncthing's discovery port (fb11890)
- An app made from the Library on an install on its own machine starts out running as the account the shares are, so it can read and write them; it started as 1000:1000, which could not open a share's folder (9832f8b)
- New container on an app whose container was removed starts from the settings it was removed with, so it finds the data it kept as its own; it started from the defaults and could fail to start, and Remove says what it keeps (e831594, 7fa3e16)
- New container on an app in the Library ends on the Docker page, where the new row and its Build are, and the app's panel says packaged by aerie as its card does (be9908f)
- A save on the Storage page shows at once; a snapshot schedule, the array's schedule or a backup was saved but the page went on showing it missing until it was opened again (a521966)
- Copying or moving a container onto or off the controller's own machine carries its data: packing, unpacking and a rename there were refused, since that machine's agent runs Docker alone and the steps came as programs. They are the agent's own now (agent 0.9.625). (6ba0bc2)
- A snapshot schedule takes its snapshots: every scheduled one was refused on the machine, since its job named no action. Snapshot now was not affected. (d8a5402)
- Other disks and shares: a mount or a backup saved on the Storage page reaches the machine at once (it could take ten minutes), another machine's SMB share can be mounted (the helper for it was never installed; Shares brings it, and a share saved brings it to a machine that already has Shares), and a backup copy set to also go to a disk or share lands there, where it was refused (3783237)
- A machine started from the USB edition whose first try at enrolling itself did not finish tries again on the row it made, where every later try of that boot was refused and the machine stayed no node until the script was run from its row (1ddc0fe)
- VM host on a machine started from the USB edition says it waits for the machine's system pool, with a link to the Storage page, where Install failed with a bare exit 1 (1753499)
- A new node that refused a controller build nobody signed says so before anything is pressed: the Library says over its cards that no toolchain or coding agent installs there and no session starts, with what the node's console can do, and Install is dead, where the install was queued, ended with a bare exit 69 and the card went on offering Install (bbd1c30)
- Install on a catalog entry's card in the Library installs it on the node in one press: the dialog that says what it is reads Install on the node's name, where the press only added it and the card went on saying Install for a second press and a second dialog (5943524)
- A node's page opened from a row that names a node just enrolled opens that node, where it could open the node this browser had picked before (d0953b3)
- A coding agent's row no longer says Signed in, reading the account for good after you sign in again as the same account on a node whose sign-in the provider had refused (4f8ac02)
- aerie login --check reports a sign-in from any of a space's repositories, where it said nothing outside the one the session started in (1f5a0f2)
- A node no longer asks the controller what changed in a worktree made on it every few seconds for as long as the worktree stands: with several such worktrees a controller spent most of one core answering, and its pages were slow to draw (cfb7cb0)
- A synced copy that a file changed on both sides held back asked the controller what changed on every pass, for as long as the file stood: it asks every two minutes now, and the node agent's log names the files once (76acd92)
- A synced copy the controller refuses to answer for asked it again about once a second for as long as it stood, which kept the controller busy while nothing happened. It asks every two minutes now, and the node agent's log says the refusal once. (770c0da)
- A worktree with no files in it yet, made on a node, was never given a folder on the controller, and the node asked about it for good. The controller makes its folder when the node first asks, and a folder left behind by a removed worktree is no longer treated as one. (65d5f46)
- A network share whose handle went stale on a node stayed unreadable until someone remounted it, and its row sent you to the host to re-export a share that was still answering. The node mounts it again by itself now; a container that was using the share needs a restart to see it. (2a65277)
- The dashboard's status read waited about ten seconds, every half minute, while it looked for each space's newest conversation on slow storage. It answers from what it last found and looks again in the background, so a conversation in progress can show its time one refresh later. (02afc5d)
- The Android app could be reported as not responding while a slow controller answered its background check or an Approve pressed from a notification. It gives the request up after eight seconds instead. (91bf725)
- A repository linked to a git host with your own access token read Authentication: Off afterwards, and a session's push from it was refused, though the link itself had pushed. It reads Each person's token, as it is, and repositories linked before are put right by the update. The Repository section also shows the link as soon as it finishes. (d6a8c78)
- The terminal's Links list cut an address short when the program had broken it onto a second line, as a sign-in or remote-control link often is. It lists the whole address. (a71f1a3)
- After a machine restarted, no agent session could start on it for several minutes though it read as online, with nothing saying why: the machine kept throwing away its own status report. It lands at once, and the Start row says the machine has just come back. (0d345f7)
- With two agent sessions of one account on one machine, a conversation begun in one space could be carried on by the other space's session, where the first space's files are not (seen with Gemini's remote control). A session now refuses a conversation that belongs to another space and says which one. (d5d520f)
- The old system's disks on the Storage page: Check says what it found in the section once its job ends, a pool adopted from the old system is listed under Pools as it is mounted, and the old system's parity disk is offered for a new pool only behind the wipe tick and named as parity, where it was offered as a free disk (0910bfe, a332045, c960fcb, efb4c59)
- The top bar's search offers only pages a press can open, where a row for a page that needs a subject left you where you were; on a phone its list spans the screen, where it was the field's width and cut each row short (1a58d5e, 5c41ec7)
- An SMB share opens on Debian and Ubuntu: Samba refused every client of a share that named a module the machine did not have. Shares made before are written again at the update, with nothing to do (f23707b, 7726407)
- Copying or moving a container leaves the original as it was when anything fails: a copy whose packing fails starts the original again, and a failed arrival clears what it unpacked (17c62bc)
- The install's own certificate keeps its fingerprint across starts; it was made again at every start, so a browser or a node that trusted it had to trust it again (27e2bc0)
- aerie tests preflight runs the checks of the repository's own rules; a repository with no rule called lint or voice was failed for lacking it (9cbe039)
- On a phone, a strip of tabs that scrolls brings the tab you opened into view; a notebook's last view could stay off the edge with two letters showing (5b356bf)
- An update no longer starts the dashboard twice: the second waited thirty seconds, gave up and left a warning in the log that the dashboard had exited, though the first went on serving (125e73d)
- A VM you stop, start or restart says so on its row from the press (stopping, starting, restarting) and shows its new state within seconds; one stopped read as running for up to ten minutes. A VM that shuts down or starts by itself shows as fast (c1b70cc)
- Installing VM host from a node's Features section works again; it stopped at once on every node (8ef372e)
- A VM is made on a Debian or Ubuntu node that had no dnsmasq: VM host installs it now, where every create there failed starting the VM's network (b82f681)
- The first VM made right after installing VM host is no longer refused; it failed for the first minute (7198b48)
- A Library entry's page no longer says its license and what it asks for twice, or an empty 'From at .' where it has no repository (7356d1e)
- Moving or copying a container whose environment could not be read no longer writes an empty environment over its own: the dialog says the read was refused and the container goes with its environment as it stands (0fc9e39)
- Edit container says when the container's files could not be read, where it opened a blank editor as though that were the container's own (0fc9e39)
- On the Storage page, the reason a form cannot be used links to the machine's Features section, where it printed the link's markup as text (25d01a1)
- A node's Room fields show the values set in Controller settings, where they always showed the built-in defaults, and the Nodes page no longer says the node list could not be read under a list that was read and is empty (f1ec261)
- The Containers page asked git about every space each time it was read, which slowed it on a controller with many spaces; it asks only about a space with a container on the page (3d6d6fe)
- After signing a coding agent in on a node, its row names the account within seconds; it said Signed in, reading the account for up to five minutes, and no session could start there meanwhile (agent 0.9.642) (76bef5a)

### Added

- Every conversation with every coding agent is archived on the controller past the agent's own cleanup (Claude Code removes its own after 30 days), and one the agent no longer has is still listed, read and resumed, with an archived pill; each account's archive is held to a size set in Controller settings' new Conversations section (10 GB by default, the last 30 days always kept), the oldest going first and never one marked Keep, which now means exactly that (50c3083, 4fa80ac)
- The diagnostics you download from Controller settings carry the controller's own logs, and a session reads such a file with aerie diag read FILE (a section, the JSON, or its logs) with nothing asked of a controller (efbef4a)
- Download diagnostics carries each node's own agent log beside the controller's, as logs/node-NAME.log, and aerie diag read FILE log --file node-NAME reads one (72b7713)

### Changed

- Kubernetes is a page of the Containers group, beside Containers and VMs, where it was Machines' Clusters; each cluster's namespaces are a table of the space that owns each, what runs there and how much of it is ready, asked again when the page is read (5dcae4a, cdede13)
- A VM can have seven further disks, vdb to vdh, where it had three (7880993)
- Install on any Library card asks first, saying what the entry is, who it is by and what installing does on that node; some cards started the install at once (8e45720)
- An install used with no coding agent says nothing of one: the doctor counts the nodes answering instead of warning that none can run a session, and Machines, People and your profile leave out the coding-agent lines they showed empty (11fbd8c)
- First run asks only for your first node; a space and a coding agent are offered after it, and your name and email for commits are asked in New space the first time they are missing (7a1830e)
- A space's permissions for what is the space's (Add to roadmap, File bugs, Add rules, Add to the design, Write the wiki, Make VMs, Manage Discord, Set schedules, Install a tool pack, Report AerieOS bugs) are one switch on the space; a repository sets apart only what acts on it: Fill in build and test, Run its container, Deploy to Kubernetes, signing, releases, pushing and its git host. Upgrading: nothing to do. In a space of one repository, what that repository set becomes the space's, so nothing changes. In a space of several, a repository's own setting for one of the space's is taken off and the space's stands; the Notifications page says once which went and what each was, to set on the space if it was meant. (4abcac0)
- No setting takes effect on its tick or pick any more: each stages behind Save and Revert. Whether a VM host's VMs may reach the LAN is set on the VMs page for that machine, in its VM host section, and the node's Features row links there; a VM's Starts with its host is in the VM's Settings… (it was Hardware…), which opens while the VM runs too; Hold the next start is a button in Advanced that an armed hold's Don't hold it takes back; the release channel, a node's Version check, the key store's Unlock for and the terminal's look each have their own Save and Revert (bf5bd32)
- The controller's address with no page named opens Home when you come to it afresh (typed, a bookmark, the app's icon), where it opened whatever this browser last had in front. A reload and Back still land where you were, and an address that names a page opens that page (33c99ac)
- The Log button on a node's row reads that machine's log for an account whose role holds Controller Write, with no switch to turn on first (42573a0)
- A page's own settings are behind a gear button beside its view switch: what a VM host lets its VMs reach, and how often the Library checks for versions. Each was a section at the very bottom of its page. The gear opens a small card with the setting and Apply. (090966e)
- A space's Memory view no longer lists a note's link to a note that is not written yet as a problem under Index. Such links are normal, and there was nothing to do about them. (dd99984)
- A machine's Reboot and Shut down are an orderly stop by themselves, in their own Restart and shut down section: the machine takes no new work from the press, waits for the jobs it is running (Go now ends the wait), ends its sessions, shuts its VMs down, then goes. A reboot comes back taking work. Force shut down, in red, powers a stuck machine off at once. (0d345f7)
- A machine's Drain is now Pause new work (and Take work again): nothing new starts there, jobs or sessions, and what is running goes on. (0d345f7)
- A space's settings are a page of their own, opened from its card, its notebook or a machine, with Back to where you were and its sections picked from a list beside them; a repository's settings stay a dialog (f3d4d87)
- File access says the machine's address and the name to connect to as soon as it is on and saved (aab8171)
- Accounts and chat read as a person reads them: a remembered browser by its browser and system, a space by its name in an invitation, chat's channels under Spaces, and a direct message's unread count on its sender's row (8152b90)
- What changes on a node by itself reaches its page within seconds, where it waited up to ten minutes for the node's next report: a container that exits, a disk plugged in or pulled, a mount that drops or comes back, a pool's health, an array sync's progress and a CI runner starting or finishing a job. An other disk you eject says unmounting until the machine has let go, and only then safe to pull; a machine you reboot or shut down keeps saying so until it is down or back (bc765fa)
- Every list in the Library (Installed, Updates, one category, a source, a topic or a search) is laid out under each category's heading with its count, as the front page is (8bb82e2)
- A Library entry's page is laid out under the questions it answers, in one order on every entry: Made by, In a session, Where it runs, What it asks for, Terms, Where it comes from. It was one column of sentences (722257b)
- Upgrading from 0.9.0-dev.7546: a node that still runs a coding agent from the copy an earlier release installed (a node that was paused, locked to its console or away) is named on the Notifications page with its agents; add each from the Library and the node moves to it by itself (f51a6fc)

### Removed

- AerieOS sends no mail: Controller settings no longer has Mail, and the bell no longer reaches a person by email. A webhook, ntfy, Gotify, Pushover, Telegram, Discord or Slack carry the bell's rows as before. Upgrading: nothing to do. The mail server's settings and its password, and each person's email destinations, are no longer kept; the Notifications page says so once to each person who had one, and to the administrators where a mail server was set. (f6887d5)
- A space no longer connects a Discord server: the Discord view, the Discord section of a space's settings, the Manage Discord permission and `aerie discord` are gone. A notification to a Discord webhook, under Where the bell reaches you, stays. Upgrading: nothing to do. A space's connection and its bot's token are taken off the controller, and each administrator is told once on the Notifications page which spaces had one. The layout file in each repository stays where it is. The bot's token still works at Discord until you reset it in Discord's developer portal. (f219478)
- A container is given the machine's NVIDIA card or no GPU: an AMD card or APU through its render devices is no longer offered (47de715)
- A Mac can no longer be enrolled as a node: its provisioner, its command in Enroll node and the Xcode helper (xcodes) toolchain are gone; a node is a Linux machine (e3b8bc9)
- A phone is no longer lent to a space: the Phone page, a space's menu and the Android app's This phone have no Lend, and a session's aerie phone install, start, stop, shot, record, touch, ui and log are gone. A session asks the phone's owner for each command with aerie phone run --why, and Approve for this session lasts an hour (86e6f4e)
- A PC is no longer lent to a space: aerie pc and Agents may: Use a lent PC are gone, and the Windows companion lends nothing (86e6f4e)
- The VS Code extension is no longer part of AerieOS: no `.vsix` is built or attached to a release, the Library offers no card for it and Controller settings has no switch for it, and the controller no longer answers its file requests. Upgrading: nothing to do. The extension's switch leaves your settings, and every VS Code sign-in leaves Profile's Signed in as you; an extension installed before stops reaching this controller, so uninstall it from VS Code. (ed70034)
- The Windows companion is no longer part of AerieOS: no `.exe` or `.pyz` of it is built or attached to a release, the Library offers no card for it and Controller settings has no switch for it, and the controller no longer keeps a folder on a PC in step with a space. A release carries AerieOS USB Maker as its one Windows program. Upgrading: nothing to do. The companion's switch leaves your settings, and every PC signed in through it leaves Profile's Signed in as you; a companion installed before stops syncing, and what its folders hold stays on that PC, so uninstall it from Windows. (1dcf252)
- No coding agent comes with AerieOS any more: Claude Code, ChatGPT (Codex), Copilot, Grok and Any model are each the catalog's, installed from the Library's coding agents by your choice, and an install used without any never asks for one. First run and Home's Getting started no longer count a coding agent among their steps, and the Library says when no agent can be installed because the catalog cannot be read. Upgrading: nothing to do. The agents an earlier release installed stay installed and signed in, each now the catalog's entry, so a newer pin of it is offered as an ordinary Software update. One that no node of yours ever installed is no longer kept, and is added from the Library like any other entry if you want it. (bbca338)
- Enroll node no longer offers reaching the controller through a WireGuard tunnel, or Tailscale as a node's SSH door: a node is reached on this network or through a public hostname, and its SSH door is cloudflared. The image and the node installer no longer install wireguard-tools. Upgrading: a node enrolled through WireGuard goes on working as it is, through its tunnel; to change how it reaches the controller, enroll it again on this network or through a public hostname. A node enrolled with the Tailscale door keeps Tailscale as it is on the machine, logged in to your tailnet, and its row no longer shows a switch for it: `tailscale down` on the machine shuts it, and an uninstall with its doors still logs it out. (e9f4bc6)
- A container is no longer published through Tailscale Funnel: the Containers page's route offers the node's address (lan), and a node no longer reports tailscale. Upgrading: a container whose route was Funnel is reached at its node's address on the same port, and every administrator is told once on the Notifications page which containers those were. The funnel itself is Tailscale's and stays up on the node, still publishing the port, until you run `tailscale funnel --https=443 off` there. (652d50c)
- A session no longer reads the controller's diagnostics, its log, the trace of what it was asked, the reports or a node's machine log (aerie diag, aerie diag log, aerie diag reports, aerie logs --node, aerie dashboard trace): a person downloads them under Controller settings, Download diagnostics, and aerie diag read FILE reads the file. Upgrading: nothing to do. A space's grants of them are taken off when this release starts, and its administrators are told once on the Notifications page (42573a0)
- A machine's Disable is gone: Pause new work does what it did, and a paused machine stays listed where a machine is picked, marked paused. (0d345f7)

### Upgrading

- A container that was given an AMD card has that setting taken off at the first start of this release, and runs without the card from its next build; its administrators are told on the Notifications page (47de715)
- A Mac enrolled as a node is named on the Notifications page at the first start of this release: remove it on the Nodes page, and take the agent off the Mac with the provisioner it was enrolled by, run with --remove (e3b8bc9)
- Nothing to do for a phone or a PC that was lent: the lease and the Use a lent PC setting are taken off when this release starts. An Android app or a Windows companion from an earlier release is told in words that lending is not part of this one; the fields an earlier Android app reads about a lend are answered as nothing lent, and leave in the release after this one (86e6f4e)
- A machine that was disabled is paused at the first start of this release, and is listed again where a machine is picked: press Take work again on its page when it should run things, or leave it paused. (0d345f7)

## 0.9.0-dev.7546: 2026-12-17

### Added

- A space switches a pack's skills one at a time: in its settings, under Toolchains and skills, each skill is a row under its pack, AerieOS's own included, with what it is for and a tick. One left unticked is not given to the space's sessions and not named in their briefing; the rest of its pack is. Read beside one of AerieOS's own shows its text there (43fb561, 2ca5dcc, 9787481)
- Read beside a skill of a pack shows its text, in a space's settings and on the pack's page in the Library, as it does for AerieOS's own: the skill is read on the node the pack is installed on, so a node's agent from before this says to update it (7ee75d7, ac2b49e)

### Changed

- The About screen credits Matt Pocock's skills, which the Library's pack of them brings to a node (0c88e27)

## 0.9.0-dev.7528: 2026-12-16

### Fixed

- A long OpenCode conversation (an export over 32 MB) shows its newest messages in the Sessions view, where it read as nothing said yet (648bec5)
- A subagent's log kept beside Claude Code's sessions by its older layout is no longer listed as a conversation with a Resume that fails (8bf2368)
- A conversation you labeled or kept stays in the Sessions view and in Resume however many newer ones a space has, where it fell off after sixty (954b345)
- In a notebook's Git view, picking a second commit clears the first one's detail at once, where it stayed on screen under the newly picked row until both had been read (ffd605a)
- A session of Gemini or Any model that was resumed and then started again is no longer given a second way to go on beside its conversation's id (9c991f3)
- aerie version follow pushes the catalog's listing on a branch that tracks another branch's name, where the push failed and the listing stayed local (d67b0fc)
- The containers guide describes dev instances as they are built and run today (8a56181)
- The node provisioner's helper no longer prints path mappings to paste into AerieOS or speaks of an account AerieOS signs in as, and its help names the stores a node has (4bb7aff)
- The bell's row for an environment that is not healthy opens its space's Kubernetes view when the repository it was last deployed from has left the space, where the press opened a view that said the name was no space and went away (a0b6c6d)
- The bell no longer keeps a row for an environment whose cluster was removed from AerieOS, which nothing could clear but deleting the environment (361187f)
- aerie version rehearse from a session on a node pushes the changelog's commit itself, where it stopped at a push that had no credential and asked for aerie git push and a second rehearse (3a066ed)
- aerie changelog add --commit HASH names the commit a line is about, where the option was taken and ignored and the line named the newest commit (d0016a1)

### Added

- Agent skills come in a pack: a pack lists the skills it carries, a space switches it on in its settings, under Toolchains and skills, and its sessions find each skill among their coding agent's own, whichever agent it is, kept out of the space's repository; a pack that is skills alone has its own kind and shelf in the Library, says pack format 8 (an earlier AerieOS says it needs a later one), and the pack builder writes one; a pack may put a note on a skill about using it on AerieOS, which a session's copy opens with, marked as the pack's and above the skill as its author wrote it (3e4e25a)
- AerieOS ships five agent skills of its own (diagnosing a bug, planning a roadmap item, asking a decision, proving a change, handing work on), given to every space's sessions unless the space leaves AerieOS's own unticked in its settings, under Toolchains and skills; the Library's Skills shelf has a card for them where each is read in full (6b55e79)

### Changed

- A node whose agent has gone quiet is said one way on every page, refusal and command: it is not answering, where some said its agent was not dialing in, offline or not connected (b164b31)
- A container whose bind folder cannot be made says the mount under it is stale also when that mount answers that the folder exists, and says so when something that is no folder is at the path (e61715b)
- A session whose coding agent's pack takes its briefing in a way this AerieOS does not know says so in its terminal, where it started without the space's rules, roadmap and bugs and told nobody (90fe7bc)
- A space's toolchain list says it shows what is installed on its node and that a new node has none, where the hint read as if a new install came with some (18321fb)

### Security

- A model router whose model id holds a quote, a dollar sign or a space no longer breaks the launcher of an agent that reads its models from the router: such an id is left out and cannot be picked (9bb1d50)

## 0.9.0-dev.7467: 2026-12-15

### Added

- The Library's Add your own has Build a pack: one form that writes a toolchain, a tool pack, a coding agent or a Docker app, checked as it is typed by the validator an Add runs, with what the catalog would still ask said beside it. It installs nothing: it hands over the pack's files as a zip for a repository of your own, and a small pointer file that says where they are (e77a4d5)
- Add your own takes a folder and a commit beside the repository, and the builder's pointer file, which fills all three. Where the pointer's copy of the manifest is not the repository's at that commit, the dialog says which keys differ before Add, and what is kept is the repository's (e77a4d5)
- Check for updates reads the repository of every sideloaded pack at once: a card whose repository has a newer commit says so, and Manifest update on it shows what that commit fetches and runs before it is kept (e77a4d5)
- A sideloaded pack kept from a public repository offers Submit to the catalog in its Details, which opens the catalog's form with its repository and folder filled in, and the pointer file that form takes (e77a4d5)
- Add your own keeps a Docker app from a git repository: give the repository, the folder and a commit, or the builder's pointer file, and Look shows the app's name, port, images, fields, network and check as its bbapp.json says them before Add keeps it as Sideloaded. Check for updates reads its repository, Manifest update on its card takes a newer commit after a look, and one kept from a public repository offers Submit to the catalog (3babc54)
- The Library lists a catalog entry only at a pin that was proven by a walk on a running AerieOS, once the catalog records proofs: a newer pin nobody has walked is left for the proven one, and an entry never proven is not listed. An install started with the dev switch lists them too, marked unproven (03b5314)
- Pack framework 7.10, for whoever writes a pack: a toolchain or a tool pack can show itself working with `use` in its bbtool.json (one to four real uses, each the files it starts from, the words it runs and what it prints, run in a session after the install by the walk that proves an entry), and a Docker app can say how to tell it is working with `check` in its bbapp.json (a path and the statuses that mean it answers, a port that takes a connection, or a sentence for an app that answers nothing); both are optional, and an AerieOS from before them takes the entry and leaves them out (2e779ec)

### Changed

- A container made from a Library app takes a newer image as soon as its registry serves one for the tag it runs, found by Check for updates and the weekly check, where it waited for the catalog to pin it; its row says which Update would take, the catalog's pin or the registry's, and a later pin of an older image is not put back (d905ee5)
- Cards and List beside a page's search mean the same everywhere: on the Spaces page the switch (it said Full and Compact) now draws a list, one space to a line with its node, its session and its repositories, as the Library, Containers and VMs pages do (f5ac96d)
- A sign-in from the page shows that it is going: a clock beside what it waits for, what to press when a link is slow to come, and Signed in, reading the account once it took, where the card went quiet and then showed Sign in again for a moment (08a5d3a)
- The services and the toolchains a release carries are held to the same proof as the catalog's entries: each service is walked on a running install before a cut, each shipped toolchain's recipe is the one the catalog proved, and one nobody has proven (xcodes, which installs on a Mac alone) is listed and installed only with dev features on (c8b2552)
- Add your own takes a pack from a git repository: pasting a manifest or uploading its files is now a dev feature, off unless dev features are on. A pack added that way before stays as it is; a new one, or a new version of it, comes from a repository (7827f75)
- Remove of a sideloaded pack is no longer refused while a node still has it installed: its recipe leaves the Library, and each installed copy stays, keeps working and is listed under Installed until it is uninstalled there (7827f75)

### Fixed

- A pack whose manifest wrote a path under the agent's own home with that home in front (its sign-in file as .foo/auth.json beside a home of .foo) installed clean, and every session start was then refused as not signed in; the install now refuses it and says how to write the path (3f47f73)
- A session whose agent ended by itself stayed listed as running for up to twenty seconds, and a conversation resumed in that time opened in the next slot, in another worktree; its node now says so within two seconds (fec32c1)
- A Codex conversation resumed from the chooser went on in the account's home folder, with none of the space's files, where 0.9.0-dev.7385 meant it to go on in the session's tree; it goes on in the tree (4d7cbf3)
- A Copilot conversation resumed beside a running Copilot session opened in its own slot and worked in the first session's worktree; its pack's resume words now name the session's tree and it goes on there (3804d36)
- A Grok conversation resumed beside a running Grok session went on in the first session's worktree, two sessions in one folder: Grok goes on with a conversation only where it was recorded, so Resume opens it in that session's slot, says which session to end while that one runs, and a resume asked for in another slot is refused (2aa8709)
- A coding agent whose own program no longer accepts the sign-in kept on a node was still shown as signed in, and every session start there was refused with no way offered; its card now says the sign-in is no longer accepted and offers Sign in (c9959c9)
- Signing in to Claude from the page waited on a link Claude had already printed, when the link started at claude.ai; the page reads it (08a5d3a)
- A toolchain installed only from the downloads its entry declares (the language servers) now says on its Installed row how they were checked (ec7acd9)
- A probe of a node's nginx (aerie devapp probe, the Containers page) is no longer refused for publishing no port: it is asked on the ports it holds on the node (2bad746)
- A member of a space saw the owner's first session of an agent there and never a second one running beside it; every one is listed (49a91fe)
- Rust could build nothing in a session: cargo run on a new project ended with linker cc not found, since its entry asked for no C compiler. It names gcc and the C library's headers as system packages, and installs take the new recipe from the catalog (5ee12de)
- A probe of a service published on its node's own address and not on loopback (the model router, k3s), or of an app on the machine's own network, said the port was shut while the service answered; the probe asks where it is published (fa6b0c1)

### Security

- A pack's coding agent could name a person's own files as its own (a rules file at .ssh/config, hooks in .bashrc, a key as what its sign-out removes) and each was written at every start; every path an agent names is now held inside its own folder, and a pack that names one elsewhere is refused at install (a5ee8ea)
- The owner's session token on a node was not cut when their last session there ended, and stood until it ran out twelve hours later; it is cut at the end, as a member's is (49a91fe)

## 0.9.0-dev.7385: 2026-12-14

### Fixed

- Under Resume, the Start dialog lists the conversations of the coding agent picked in Start, and says when that agent has none on the space yet, where it listed every agent's and offered a Claude conversation to go on with when Gemini was picked (322898b)
- Resuming a conversation that was carried on in another session of yours continues from its newest copy, in the Start dialog, the Sessions view's Read and Download, and on a node, where an older copy left in the first tree was resumed and the newer turns were dropped; a conversation another account made visible is read and downloaded, never resumed as yours; and one conversation file with an odd line no longer empties every conversation on the space (3c858f4)
- A conversation a session resumes is known to be running from the moment it starts, and stays known across a controller update, so Resume shows it as running and a second start of it is refused rather than two sessions writing one conversation; and Restart on a session not yet in a conversation starts fresh, where it took the space's newest conversation, which with two sessions was the other one's (3c858f4)
- Two sessions of one coding agent on a space each keep their own guard file and their own folders in the session's view, where a second session's start rewrote the first's walls with its worktree's and both wrote one record under one process id; and a conversation of a Codex, Copilot, Grok, OpenCode or Gemini session resumed in a second session is found in the account's other trees rather than refused as deleted when the controller cannot be reached (66fe69e)
- A session on a node runs each coding agent from its pack in the toolchain store even when a copy was installed by hand into the account's own bin folder, which ran in its place in every session on the node while the Library described the pack's (5b4b6e4)
- A Codex conversation resumed in a session whose tree differs from the one it was recorded in goes on there without Codex asking which directory to use, once Codex's pack is pinned with the words that say so (512dc00)

## 0.9.0-dev.7369: 2026-12-13

### Fixed

- A space's memory history shows each person the changes to their own memories alone, where anyone who could read the space saw every person's memory names and descriptions (d05fc2b)
- aerie bug fix closes only the bugs it names: a note that starts with a number, such as 3 tests added, no longer closes B3 as well (95a2ac3)
- Over the API, a bug edit changes only the fields it sends, and a rules save that sends no list is refused, where each could empty what it never named (19fb372, 615603a)
- A session is told about a change somebody else made to its space's notebook even when it read or wrote its memories or design just after, where that read marked the change as already seen (823e723)
- A Rules or Memories save that was refused, because somebody else changed them first or the server could not be reached, no longer says saved (cadc104)
- With two people on a space, each one's own memory edits no longer read as somebody else's change, and a session's memory edits show as the session's in History (c8027bd)
- A design saved from the Design view, by aerie design edit, or by a session's save approved later is refused when somebody else saved the design since, where it replaced their save unasked; and Write the file refuses to write through a link in the tree (3eac223)
- A session's batch of roadmap changes, once committed, shows every change in History: a reword and new details on one item are both kept, and a step changed after the one above it was removed is no longer lost (922af8e)
- A step moved within its item or put in another place now shows in the roadmap's History, and a session's batch can no longer be reverted over such a move made meanwhile (5a3d548)
- aerie memory add --type space works as its help says, where only the word project was taken (285ebd8)
- aerie rules add and edit refuse a flag they do not know, or one with nothing after it, where it was saved as part of the rule's words (ae08bdc)
- aerie bug history and aerie history say what is wrong with a count that is not a number, where they stopped with a traceback, and aerie roadmap history no longer shows every line for one (7e57f58)
- A change staged on the Roadmap view stays on screen when something else is saved or approved meanwhile, where it vanished while the view still counted it unsaved (1b893d8)
- A wiki page somebody else saved while you were editing it can be saved again over theirs once Read has shown theirs, where every Save after the first was refused; and Cancel asks before dropping what you typed (4c458f4)
- A roadmap step sent to a session is marked sent even when a step above it was removed while it was being typed, where the mark went on the wrong step; and a session's batch, reverted, now updates an open Bugs tab (8d9dc08, c8f612b, 6ac7ea7, 8258079)
- A session is told when somebody changes its space's wiki, as it is for the bugs, rules, memories, settings and design (588511f)
- aerie bug add --from and aerie roadmap add --from keep everything their records hold: a bug's notes, and an item's details and step targets while it waits for approval (16c465b)
- A session's change you approve is shown in History as that session's and that person's, with you as the one who approved it, where it read as yours; and an approved wiki removal no longer takes an edit made after it was asked (595e6ab)
- A Gemini session can be resumed: its conversations are listed under Resume and read back in the Sessions view, once its pack at format 7 reaches the catalog, where they were never listed (96d89fa)
- An empty History says what narrowed it (the window, a search, or both) rather than always asking to clear a search nobody typed (d7f5d02)

### Added

- Any change to a space's notebook can be taken back: aerie history and the Roadmap, Bugs and Memory views' History show each change with an id and an Undo, and aerie undo ID does the same from a session, putting back what it changed as it stood (a removed step returns in its place with its marks); it refuses over a later change and names it, and an undo can itself be undone (668c76b, 8926bca, f1bb5dd, f8225ce)
- Step verbs name a step by the number it was first given (aerie roadmap step done R4.3), wherever it is now, so a run of them on one item cannot land on the wrong step after a removal (deacadc)
- Under Resume, the Start dialog says when a coding agent's conversations are not where its pack says, naming the path, for every agent, where the list was quietly short (87790da)

### Changed

- Removing a bug report, a memory, a wiki page or a roadmap item no longer asks first: it goes at once, and its toast offers Undo, as does a section's Save; the Design view and the Briefing's rules have a History with Undo, as the Roadmap, Bugs and Memory do; a change that met a newer copy shows what is there now with Keep theirs and Use mine in every view (56d8d3e, d9312e4, e6c7fa3, 5e610e1)

### Security

- A session's aerie roadmap add --from and aerie bug add --from read only files inside its space, where a request made by hand could name any file on the controller (191cfe3)

## 0.9.0-dev.7305: 2026-12-12

### Added

- aerie devapp rebuild --ask waits for a person's Approve whatever the space's setting says, for a container other people are using (23f04fa)
- A repository can ask that every change since its last release has a changelog line, a closed bug or a reason for neither before the next one goes out, and aerie changelog missing names bugs closed after their fix had shipped (c453bc4)
- A coding agent whose pack would write over another agent's files in your home, or take one of AerieOS's own names, is refused with both named (d935157)

### Changed

- A coding agent no longer stops to ask about a command that only reads, such as a search, a file listing or git status, where it takes AerieOS's answer (d935157)
- Pages and replies that meant any coding agent said Claude; they now say coding agent or the agent's own name (dc50b73)
- A retired node's folder on the tool store is removed with its retirement, with nothing to press; the Library no longer carries an unexplained Remove, and a folder from a node never enrolled on this controller is named on the Installed page with its own Remove, since another AerieOS sharing the store may use it (c288047, cbc2a61)
- Look names every key a pack's manifest carries that AerieOS does not read, at any depth and by its full path (agent.hooks.promt_fires), one line each, so a misspelled key no longer turns a feature off in silence while you try a pack before submitting it (df16fb9)

### Fixed

- A coding agent can run its tests on the space's test node: the bell shows an administrator the exact command and Approve starts it, where it used to be refused every time (e2cd181)
- A maker's own icon in the Library is the size of the stock ones and on the same tile, where it was nearly twice as big (06e5033)
- A new or cloned VM is refused a name whose disk file another VM is using (NAME-d1 beside a VM called NAME with a second disk), where making it could overwrite that disk (9f4927a)
- Codex, Copilot, Grok, Any model and Gemini can run a space's tests and builds, where AerieOS refused them every time with a way round only Claude has (d935157)
- Two coding agents on one space each hear what changed in its notebook, where the first to speak used up the news for both, and a new session is no longer told of an earlier one's start (43fc6fc)
- The sync no longer leaves a file of its own in a coding agent's work folder (43fc6fc)
- Any model runs under AerieOS's guards again on the OpenCode 2 its pack installs: a refused command or prompt does not run, a house rule's check that sends a turn back is heard, and its conversations are kept and can be resumed; it also starts with OpenCode 2's own options, so a picked model and a space of several repositories no longer end the session at once (e83e7a5)
- Every coding agent's edits are held to its session's tree file by file: a patch of several files is checked for each one, a link that leads out of the tree is refused, and another account's notes and conversations cannot be edited, by the one rule Claude Code's own deny list is now written from (7e05a9a, 8b481a7)
- A second coding agent or a second session of one keeps its conversations when it ends on a node that gives each session a view of its own, and each keeps its own briefing and first prompt, so starting Codex on a space no longer rewrites Gemini's briefing mid-conversation (3fbf542, 49c4b11, e435095)
- A coding agent whose launcher cannot be written refuses to start rather than running with none of its guards (918f518)
- Resume after an outage goes to the coding agent and session that were held, and the bell says which (4ecfed3)
- Copilot asks before the aerie commands and plain reads, as its Installed page says, and a coding agent is approved for them only where its manifest says so (f0f9322)
- While AerieOS is away, Gemini, Any model and any coding agent somebody adds may keep their own notes, as the refusal says they may (5c86ed5)
- A house rule's check that sent a turn back is checked again at the next turn for every coding agent, not let through once after an interruption (1a4d6ee)
- Every coding agent's sessions and worktrees are read the same way: a second session's builds are listed, another person's Codex branch is shown as theirs, the Sessions page opens every agent's sessions, a session just started is no longer shown at work or asking, and the first agent's sign-in is no longer read as signed out when its file cannot be read (8213e72)
- A coding agent or tool pack no longer asks to be installed again after an update that changed only what AerieOS itself reads of its pack; Install again is offered where what lands on the node differs (c2813f5)

### Upgrading

- Any model needs OpenCode 2 on each node where you use it: where its row says 2.5.0 is out, press Software update before starting a session. (cdee361)

## 0.9.0-dev.7247: 2026-12-11

### Added

- Library entries show their makers' own icons where the maker allows it, for Zig, the Android tools and the coding agent Any model, with any line the maker asks to be shown beside them (bc95ce1)
- A coding agent's Library page links the terms its maker puts on it, and a service's page names the licenses of the programs it runs (bb8e8a3, 041d60c)
- The Library says at its foot that its entries install other makers' software from each maker's own source and are not affiliated with or endorsed by them (dfccb27)

### Changed

- Check for updates on a node takes about a quarter of the time it did: it asks about several entries at once (ee8efea)
- The new pool form never offers a disk that has something mounted on it, and says how many are in use (c65f916)
- A coding agent may run pgrep -f to list processes; it is still refused where a loop waits on it or a kill is fed by it (28b4b8f)

### Fixed

- A removal refused because something runs from the tool offered End these and update, and pressing it installed the tool; it now offers End these and remove and removes it. A node whose agent cannot end processes says so in the job's log (7ba7f00)
- A space's settings Save shows it is saving the moment it is pressed, and says Saved when done; on a busy controller it used to sit for seconds looking like the press did nothing (5d8e1ee)
- A phone browser brought back from the background no longer shows a connection error or says AerieOS is restarting when it is not (f1d58e1, 4e5f4e5)
- A Library card names its tool's maker whole at a desk, its pills moving to the line below, where it used to be cut short beside them (34cad3d)
- The controller's Update does the same from Updates, the bell and Home: it asks first, uses the right kind of update for the machine, and installs the version it named (4764bdb)
- An update that did not come up is said on the bell with the release and the build the machine is back on, and is not tried again by itself (7380271, 0f42fb9)
- After a controller update an open page reloads on the new build by itself, and an administrator is told what it updated to (d719bfb, f4ca55e)
- An AerieOS machine whose update is written and waiting says Restart, where it kept offering the update it had already taken (8ebddc8)
- An update window that could not start its update tries again later, where one failed try used up that release (2ba1a16)
- A machine that fell back to the build before gets its configuration as it was at the restart (4960c1c)
- An install is only offered a release it can check, and says when a newer one needs another taken first (f990bcc, 0f42fb9)
- A start the container edition refuses shows the reason and the way back in the browser, where it was a dead page and a restart loop, and the way back keeps the install key (3c9a81d, b4613f4)
- A node that will refuse an agent update for its signing key says so and what to do, where every place said to press Update again (d85736f, 7380aa1)
- A job waiting on a node no longer holds back that node's agent update, and the update no longer holds back the job (1363376)
- The automatic configuration backup runs while nodes are online, and at least once a day while anything changes; it used to wait for a quiet that never came (ba86ec8)
- Two saves made at the same moment no longer lose one of them (d9c3525, a2f85d2)
- Reset, and a move or a restore cut off half way, leave a controller that starts (2a9b11f, c822743, fe6fe47)
- A listing of the spaces folder that fails part way no longer takes the spaces it did not reach for deleted (20c25fe)
- A snapshot's restore says how many files are missing and writes nothing, where it skipped them and said it was done (d6cc05c)
- An upgrade of the database stopped half way leaves nothing for the next start to stop on (48dd008)
- Moving a storage folder into one inside itself is refused, where it deleted what it held (bd56fad)
- A container's copy or move that was cut off can be sent again (417bfb4)
- A container removed while it was being built does not come back (bddb912)
- In a notebook's Docker view, the buttons on a container's row answer at once and act on that container's own node, where they changed only the Containers page or another node's nginx (e6ccdca, 36194a0)
- Destroy on a storage pool asks for the pool's name, and removing a capture, a hostname or a mount asks first as its neighbors do (ccd3834, 7d132d6)
- Disks that have spun down stay asleep, where a check every ten minutes woke them (946e2ca)
- A disk with anything mounted on it, and the disk the system runs from, never go into a pool (16dbe63)
- A takeover checks that the fullest data disk fits the parity disk before it starts (5a81180)
- Unlocking an encrypted pool mounts that pool alone (ec159c4)
- A backup to a share deeper in /mnt sees that the share is mounted (e1ae964)
- An NFS share on an IPv6 server mounts (244d58e)
- A removed VM takes all of its own disks with it and none of another VM's, and a cloned VM has firmware settings of its own (87876a1, 6ba09e3)
- A USB device given to a VM by its port is never swapped for one like it that the machine itself is using (746d49f)
- Removing the NVIDIA driver takes out only what came with it (e6ae369)
- The Windows companion checks which controller it is talking to before it sends a password, and on every connection after (7990bc3, 0d9b174)
- The Windows companion takes only an update newer than it and meant for its channel, and files whose names differ only by case no longer get stuck or lost (79ff68e, 6b4bfc6)
- The Android app signs the terminal out when a pairing is forgotten, and the VS Code extension takes its address only from a person's own settings (5cbd1d7, fd12bd5)
- A container that mounts another space's files waits for a person's Approve before it is built (5df229f)
- A pack that names system packages is an administrator's to add (87fe8cc)
- Git work of a person who gave no token uses the space's own and never somebody else's (374b132)
- Synced files, restores and uploads stay inside their own space's folder, whatever links it holds (dee6a49, 41de69a)
- Connections that send nothing no longer use up the dashboard, and one node's bad reading no longer breaks the Nodes page for everyone (3e8c232, ef6c824)
- A read of the controller's settings, its tunnel and its certificate is for accounts that may read the controller (1e845ea)
- A VM's open Screen closes when the account's right to it ends (cb88be0)
- A node's enrollment token is never on a command line, and its Enroll script can be run again on the same machine (bd2747b, 83cdce3)
- Changing the install key a second time finishes the first change before it starts, so nothing is left sealed under a key that is gone (713f69b)
- A search in Files with an expression that never ends is stopped when its time is up (37c0552)
- A move or delete in Files goes to the folder it was asked in, even when the page has moved on since (6fa9350)
- Two spaces whose names differ only in punctuation no longer share memories and conversations (f4198ae)
- One session's revert of a batch no longer undoes another's changes (08d155d)
- Ending a session never ends another whose name begins the same, and a session that ran somewhere else is said so (e25d94b, c895386)
- A node's late check-in, a sync or an update no longer closes an open terminal (85b7616)
- Buttons whose press was refused come back as they were, where some kept the working ring (a51f4fa, 226468f, c93f9b4)
- A read that failed is tried again, where a help page or a job's message stayed wrong until the page was reloaded (a789c94, 81d1929, 96c79de)
- A chat opened while another was loading shows its own messages (9451e07)
- Installed says a node has not reported yet, where it listed every tool as installed (fb3c4f7)
- A git push cut off by its time limit says whether the remote took it (d9c989b)
- The refuse guard on commands reads past a hash inside a word (23c3292)

## 0.9.0-dev.6998: 2026-12-10

### Changed

- The Nostromo theme is redrawn: steel plates with square corners, an amber lamp for what is chosen and a hazard stripe on the dock in its dark half; pale rounded panels and hazard orange in its light half. Its drawn backgrounds are gone (7906f8a)

### Fixed

- An update that a node refuses because something is running from the tool now says what holds it, and offers End these and update: one press ends those and updates. A language server kept open by a coding agent's session no longer blocks a Node.js update for as long as the session lives. A refused update also says why on the Jobs page, where it read exit 1. (db7e528)

## 0.9.0-dev.6988: 2026-12-08

### Changed

- OpenCode moves to its pinned version 2.4.6 (cca32c2)
- The group you are in on the rail is drawn as the page's main buttons are: the same edge and sheen over the fill (1767509)

### Fixed

- A node that checks releases against a pinned key refused the whole bundle on 0.9.0-dev.6975, so no coding agent could be installed or updated there; it takes the bundle again once its agent has updated itself (7edab29)

## 0.9.0-dev.6975: 2026-12-08

### Added

- A coding agent's manifest can say what a session's view keeps for it (pack format 7, agent.launch.view): a folder of its own under /tmp that a session started again finds where it was, and a folder under its own in the home that each session has for itself. (b92a1e5)
- aerie login --agent NAME signs in to any coding agent in a terminal on a node, where it signed in to the first one alone. (7ade7e7)

### Changed

- Every coding agent is installed, updated, removed and signed in the same way, whether AerieOS carries it or somebody submitted it. Each is a card under Coding agents in the Library with its downloads declared and checked, installed into the node's toolchain store by one job; Software update and Remove are the same presses for all of them, the Installed page shows the same sections for each, and a space switches an agent under its Coding agents and nowhere else. A newer version of an agent arrives as the catalog's moved pin, where Check for updates used to ask each maker for its latest. Upgrading: nothing to do. Once a node's own agent has updated, the coding agents an earlier release installed there move to the store by themselves, in a few minutes and with no session ended, and each person's sign-ins and conversations stay where they are; a coding agent that came as a pack and was left off in a space's Toolchains list is on there now, and is switched under Coding agents. (28af9f9)
- The phone app offers on Start the coding agents the node has installed and no other, and Restart for any agent with a conversation to go on with. (28af9f9)
- The toolchains and coding agents AerieOS installs move to newer pinned versions: JDK 21.0.13.1, uv 0.13.13, the Kotlin language server 271.3588, xcodes 2.2.1, Claude Code 2.1.332, Codex 0.174, Copilot CLI 1.0.122 and Grok 1.0.106, with newer Python and npm packages for audio, PyTorch, documents, diagrams and FTP; the model router's and nginx's images move to their tags' newest builds (44bf7d6, 99f9cdb)

### Fixed

- A Library card whose maker and tier did not fit one line put the tier under the maker; the maker's name now shortens instead (e0420af)
- A compose that reads the node's docker group id as BB_DOCKER_GID, as files written before 0.9.0-dev.6940 do, is handed it again; on 6940 one that required it would not start (ed2ef57)
- Start agent offers a coding agent installed from a Library pack, such as Gemini, on a node that has it; before, only the agents AerieOS ships were listed. (90e1dd7)
- A pack switched off for not fitting this AerieOS says so on its Library card and its Installed row, where it used to offer Install (e49426a)

## 0.9.0-dev.6940: 2026-12-04

### Added

- A space's agents can put a rebuild of its container or a deploy on a timetable: aerie schedule add in a session asks for one, under a new Agents may setting, Set schedules, that starts on ask and puts each schedule on your bell with when it runs and what it does; every run is held to that setting and the action's own again, and the Schedules page and the space's Docker view list them to run, pause or remove (50fd3c6)
- A pack's manifest can say what it is in one word, kind: a compiler or SDK somebody packs says toolchain and is filed with the toolchains (catalog framework 5.5). (b57394a)
- Software update opens one dialog for everything the Library installs, a coding agent, a toolchain or a tool pack: the version there and the version served, what it interrupts on that machine, and what changed, with the maker's notes for the versions in between where the catalog keeps them and the link to them where it does not. (bcc3b91)
- A coding agent a pack brings can say everything AerieOS's own agents say, in the same words (pack format 6): how its model and effort are picked, how it takes the briefing, how a conversation is resumed by its id, how it is known an account is signed in, how its trust-this-folder question is answered and where its hooks file lives. The older words keep meaning what they meant. (85e492b)
- A coding agent a pack brings has its conversations in the Sessions view and under Resume, read back as a shipped agent's are, where its manifest says the shape of log its program writes. (481b016)
- A compiler or SDK somebody packs as a toolchain need add no command under aerie tool: its programs on a session's PATH are enough (pack format 6). (f65f0de)
- A shipped coding agent's models, options and hooks are corrected by the vetted catalog between releases: where the catalog's copy of an agent's adapter is newer than the release's and holds the agent to no less, Start and every node use it, and the agent's page on Installed says so. (5b9491a)
- What stays the same from one release to the next is written down and held by lint (docs/compatibility.md): what an install stores, the protocols between machines and apps, the command line, a release's files and the catalog, with what a patch, a minor and a major release may each change. From 1.0 no minor release ends a node's sessions (the agent's compatibility window becomes the major), and an install updates from any release of a major to any later one in one step. (9dcc002)
- The Containers page's chips offer Updates while any container has one due, first after All with how many: pressed, the list is the containers with an update and no others, as the Library's Updates chip does. (a9de299)
- A webhook the bell reaches you through is sent a body that says its format, and with the words as before each row it is about: its kind, a key that stays the same while the row stands, its title, text and address. A receiver you wrote can route by kind and tell rows apart by key (docs/people.md). (aa0d771)
- The editor extension signs in as a device of yours: an account with two-factor sign-in gives its authenticator's code and is in, the editor is listed under your devices on your Profile where Sign out ends it, AerieOS: Sign Out ends it on the controller too, and its sign-in opens the files of your spaces and your agents' sessions and nothing else of the dashboard. An extension already signed in keeps working. Open Agent Session offers the coding agents the controller has, one a pack brings included. (d30fb9c)
- A phone app or a session's command too old for the controller is told so in one sentence that says what to update, where it used to meet answers it could not read. The API page (docs/api.md) says who calls each route. (d30fb9c)
- A backup and a move bundle say in their own details how they were sealed and how a backup's key is made from its password, and every release keeps one of each that every later release is tested to open: a copy made today is restored by a build years newer. (f06713e)
- In the phone app, a space's changes waiting for your approval have a note of their own with Approve and Deny, which answer exactly the changes it names, and each space's row on Spaces says when its tests last ran, or that they are running, and its newest release. (8b37760)

### Changed

- A coding agent no longer asks a person about each aerie command the first time it meets it: every agent is told that the commands that only read (status, help, map, jobs, logs, the tests and the rest) need no asking, beside the ones a space's Agents may already decides; what runs a command of the session's own choosing (aerie run, gpu run, shell) is still the agent's to judge (7da1d4c)
- Copilot CLI's page on Installed says why it still asks before each aerie command: its own rules can allow aerie only as a whole, which would let aerie run through unasked, so it is handed none; its prompt's own choice to stop asking for a space is yours to press (f5eddff)
- A page shows what it last read at once after a reload, an update's reload included, where it used to sit on placeholders until its slowest read answered: Containers, VMs, the Library, Installed, nginx, a space's Git and Artifacts views, Jobs, Storage, Users, Roles and Schedules; the fresh answer replaces it when it comes. What is kept is the signed-in account's, in that browser tab alone, and is cleared at Sign out and on the sign-in page (666d67c)
- Containers, a space's Git view and its version also come up at once in a browser tab that has read nothing yet, from what the controller last answered that account, and a read still unanswered after four seconds says what it is asking and of which node in place of a silent placeholder (1d3f11b)
- The page is lit and carries color where it read flat: a glow of the scheme's two colors behind each page, a lit edge and a shadow on every card, headings and the header as bands of the scheme's colors, Home's tiles and every state's pill filled with color, the group you are in filled on the rail. A color that differs says something differs: a tile turns green, amber or red only for what it reports, and the rail's color only says where you are. In all twelve schemes, dark and light, with every word on a tinted surface measured at AA; asking the system for more contrast turns it plain (81814a9, 891ec2b)
- Typing on a phone: the page is sized to the on-screen keyboard, so in the dock's terminal the header and the tabs stay on the screen, the terminal fits the room above the keyboard with its key row on the keyboard's edge, the bottom bar is put away while you type, and a dialog and the chat's box end at the keyboard. Chrome on Android used to lay the keyboard over the page and scroll the top of it away (51c8241)
- Updating a coding agent that came as a pack ends its sessions on the machine first, as updating one AerieOS ships does, and a pack whose catalog pin moved is one Software update in the place of a separate Manifest update. (bcc3b91)
- Update on a container's row, on nginx's own page and on the Scanners' opens the same dialog, saying what is pulled and what is down meanwhile. (fb82914)
- Home's tiles stand in even rows at every width, never five across and one left over, and Reduce motion sits beside Dark, Light and System in the gear's menu. (86a5c3a)
- Start, Resume, Restart and End work the same way for every coding agent, by the same presses, and a new space's first-session dialog names the agent it starts. (6ab39cd)
- The coding agents AerieOS ships are rows of data, one file: a model list, a flag or a hook's name is corrected there, and the page, the server, the session's guard and its launcher name no agent. (a58fc51)
- A space's settings can switch off any coding agent, the first included, as long as one stays on: the last one ticked is held and says so, and Start opens the first agent left on. (2586f20)
- No coding agent starts without its guards: where an agent's hooks or settings cannot be written its session is refused with the reason in its tab, where some agents used to start with a warning. (7e75154)
- The phone app lists the coding agents the controller has, an agent a pack brings and a model list the catalog corrected included, and keeps no list of its own. (df2f3a3)
- A tool pack's install steps run in a view of their own on a node the provisioner set up: the pack's own folder is the one place they write, the node's other tools are read-only to them, the job account's home, the workspace and AerieOS's state are out of sight, and they see no process but their own. A node says which it does before anything is installed and Look repeats it for the node the page is on, the pack's receipt in the Library says whether its steps ran so, and the job says why where a node gives them no such view. (a000ab3)
- The pack format says what it promises from one release to the next: a patch release changes nothing a manifest says, a minor may add keys and a new format and still reads every older one, and a key is only retired at a major release after Look and the catalog's check marked it as going for a minor. The vetted catalog serves the stable releases of the two newest minor lines and the newest dev build (docs/tool-packs.md, What is fixed, and how the format grows). (63fdab3)
- A state file that cannot be read is never written over: a save that would have replaced it with an empty view is refused in one sentence naming the file, a copy is kept beside it, and the Doctor names it until it is mended or put back from a backup. While the second factors' file cannot be read nobody signs in on a password alone; while their records cannot be read, the machine's other mounts stay as they are and no kept build is cleared. A /config that lost its stamp is told which kept copy to put back, where it was told to install fresh. (a480479)
- An install asks aerieos.org first for its releases, a release's files and the vetted catalog, and is sent on to where each is kept; GitHub is asked by its own name when the site does not answer. So those can move without cutting an install off. Signatures and digests are checked as before, the site is sent only the name of what is asked for and keeps no line of it (docs/privacy.md), and the catalog's Address under Controller settings shows the new default; an address you set yourself stays. (ffcbc1c)
- An aerie verb says how it ended by its exit code: 0 done, 1 failed or refused, 10 held for a person's answer (it was 0, the same as done), 11 denied by a person and 12 nobody answered (both were 1). A script that goes on after a success now stops at an ask that waits. aerie help ends with the codes and with who each verb is for: public, a session's, or AerieOS's own. (d30fb9c)
- Every --json a verb prints is a document that says its format and kind first. aerie settings --json prints the settings its verb names and no longer the stored record as it stands, and aerie rules --json is the rules' document as aerie roadmap --json is; the plain list is aerie rules --effective. (d30fb9c)
- What a repository carries for AerieOS has one home, .aerie/ at its top: version-stamp, release-files, after-release, discord.yml. The places they were read from before (tools/version-stamp, .release-files, deploy/discord.yml) are still read, so nothing has to move, and aerie discord pull writes a new layout to .aerie/discord.yml. (be164f5)
- Listing, removing and making are one word each on every aerie verb: list, remove and add (aerie vm add, aerie container add, aerie wiki remove, aerie memory remove, aerie capture list). Every spelling there was before (ls, rm, new, create, forget) still works and is no longer shown in the help. (abfbc0e)
- More is sealed at rest under the install key: the private keys of the certificates served through a node's nginx and the ACME account's key, each account's share password, and the settings of containers taken over from another system. Upgrading: nothing to do; an install seals them at its first start on this release, and a build from before it then refuses this configuration, so going back means the copy the update took first. (f06713e)
- What aerie says of its own starts with [aerie], where it started with [builderbot]: `[aerie] ERROR: ...` is the line that says why a verb failed. Upgrading: a script that looked for the old word looks for the new one; logs kept from before are still read. (ee1ecd8)
- What a job and a session are handed starts with AERIE_: AERIE_NODE_ID, AERIE_JOB, AERIE_JOB_WORKSPACE, AERIE_JOB_PROJECT, AERIE_CACHE and AERIE_ROLE. Upgrading: nothing to do; the names they had (BUILDERBOT_NODE, BUILDERBOT_JOB, BUILDERBOT_WORKSPACE, BUILDERBOT_PROJECT, BUILDERBOT_CACHE, BUILDERBOT_ROLE) are still set beside them, so a build script that reads one keeps working, and one a unit file or a profile still sets is still read. (b0429bb)
- Every setting in the environment and every variable a session, a job or a build is handed starts with AERIE_, where it started with BB_ (AERIE_SECRETS_DIR, AERIE_ACCOUNT, AERIE_TOKEN, AERIE_PROJECT, AERIE_BUILD_VERSION and the rest; docs/reference.md lists them). Upgrading: nothing to do; an env file, a unit file or a script that still sets a BB_ name is read as before, and what a build script or a pack reads (the build's stamp, the session's token and space, the library's place) is still handed under its BB_ name too. (ab3bb76)
- aerie diag log --file boot reads the boot log; the word it had before still works. A new install names its database, its boot log, a pool's backup folder and a backup copy after AerieOS; an install made before keeps the names it has. Upgrading: nothing to do. (9481e89)
- The metrics at /metrics are named aerie_jobs, aerie_nodes, aerie_node_running, aerie_node_cpu_pct and aerie_node_mem_used_mb. Upgrading: a dashboard or an alert that reads the metrics by their earlier names reads these. (6336c9d)
- A runner AerieOS registers is labeled aerieos, beside self-hosted, linux, its architecture and its node's name; a runner registered before keeps the labels it was given. Upgrading: a workflow written for a newly registered runner names aerieos in runs-on, or self-hosted and the node's name. (7446127)
- What a new space, home or node is given is named after AerieOS: a space's brief (AERIEOS-BRIEF.md), a home's first phone (aerieos-API), a coding agent's hooks file (hooks/aerieos.json for Copilot CLI and Grok Build, plugins/aerieos.js for OpenCode), and what the provisioner puts on a machine (its nftables tables, slice, units and the Docker label); a space, home or node set up before keeps the names it has, and both are read. (18ced14)
- A release's controller bundle unpacks into a folder named aerieos-VERSION. Upgrading: nothing to do for an install; a script that unpacked one by hand and named its folder names the new one. (253c986)

### Removed

- docker-compose.yml reads AERIE_TAG and AERIE_PULL alone. Upgrading: an env file that still sets BUILDERBOT_TAG or BUILDERBOT_PULL sets AERIE_TAG or AERIE_PULL. (b0429bb)

### Fixed

- A space's Git view and the version on its Artifacts view were each read twice every time they opened, the second as soon as the first had landed, which on a large repository doubled the wait (3fef5b0)
- A coding agent that comes as a catalog pack, such as Gemini, was counted among the toolchain updates on the bell; it is a coding agent there and on every page, and the bell counts each agent's own sessions an update ends. (b57394a)
- A restart no longer forgets when the toolchains' versions were last checked on an install that keeps a pack or has taken a newer row from the catalog. (ade9038)
- A coding agent the page does not sign in (Any model, or a pack's agent that signs in in its own terminal) could not be started on a node: Start said it was not signed in there and offered a sign-in that did not exist. (6ab39cd)
- A node's line of coding agents left out one whose program is not called by its id, so Any model was never listed where it was installed. (6ab39cd)
- aerie tidy in a ChatGPT, Copilot, Grok or Any model session found nothing a tool call had left running in the background: it knew only one agent's program. (40aef67)
- A session refused with a reason (not signed in on the node, an agent not installed) also said its terminal had ended before it started, at an unknown line. (04eabe1)
- On a phone, a press that opens an installed thing's page at one section (Sign in from Start, a card's Configure) left that section folded. (e4a5e7e)
- In the phone app, Any model was said to be not signed in on a node and could not be started: nobody signs in to it. (df2f3a3)
- The phone app's color schemes had drifted from the dashboard's themes: they are the same twelve again, both halves. (8b37760)
- Removing the shares feature from a node now sees a share served over NFS alone and leaves its daemons running for it, where it took them away from under the share. (a520bd4)

## 0.9.0-dev.6752: 2026-12-01

### Added

- The ISO installs AerieOS: booted on a machine with a screen, its Install entry shows one page there that asks which disk AerieOS goes on, lays it out and restarts the machine; the page is served to that screen alone, and a machine with no screen is installed from the console as before (7f02c45, a991341)
- Link to a git host and New space's clone offer the tokens you already keep for that host: the ones the host says reach the repository are listed, the first picked, and nothing is typed again; Use another token is always there, so a token that works can still be replaced (aae0c7f)
- Link to a git host takes a repository that already holds the space's history, so a space can go back to a repository it came from: at the same commit nothing is pushed, behind it the missing commits are pushed, ahead of it or moved apart the remote is set and you pull or merge first; a repository with no commit in common is refused, and nothing is ever forced or replaced (aae0c7f)
- A space cloned without push rights can be given them: Allow pushes in its Repository section takes a token you keep, one typed, or a deploy key, and tries it against the repository first with a push that sends nothing (aae0c7f)

### Changed

- The Doctor says when the vetted catalog could not be taken (no answer, or a signature that does not hold), where the Library showed what it had kept with no word of why (ec2c21d)
- An install's weekly check-in comes a week after the last, half a day either way, and the site keeps the day of it, not the second (fb8cad9)
- The VMs page follows the node picked in the Containers group's header, with its state beside it, as the Containers page does, and a space's VMs view in its notebook has Cards and List and says the node its VMs are on (1f979ca)
- The node picked in the header carries across Machines, Build and Containers and stays picked from tab to tab: every node is offered on every page, and a page whose feature the node lacks says so instead of switching to another node (86d27b6)
- A bare-metal update that did not come up and went back is counted once, as the appliance's is, when Count this install is on (e397d05)
- The catalog moves the pins of what Aerie packages by itself every day, so a coding agent's newer version reaches the Library in about a day and a toolchain's, a service's or a Docker app's in a few, where each waited for a maintainer to sign it. A pin moves that way only when nothing but the pin changed, it has waited, an image's new digest scans no worse than the one pinned and, where its maker attests to its builds, carries that attestation; an install still checks the catalog's signature and every pin's digest, and runs none of it (53ef548) (973710b)

### Removed

- The migrations and upgrade snapshots for releases before 0.9.0-dev.6645, which no install can come from now (653d7a8)

### Fixed

- A bare-metal install updates from one dev build to the next: every dev build of 0.9.0 said it was 0.9.0, so the update took the new one for the release already running and refused. An install made from 6645's or 6665's bundle shows 0.9.0 as its version until its next update (fcc12b0)
- A startup hook of your own that finishes inside a second no longer stops the controller from starting when it is the last one (fcf96aa)
- Stopping the controller after its dashboard had been restarted once saves the open sessions and asks the dashboard to finish, where it waited to be killed (f4c4192)
- A node's Agent log tab reads the log for a person with the Debug grant, where it always said the log could not be read (2649804)
- An AerieOS machine whose address on its network changed keeps its own node: at every boot the node is pointed at the controller's address the machine has now, where it went on dialing the old one. The first boot also waits for a network that comes up late and enrolls on a network with no gateway (0e0b8d6)
- An image or an instance's data shipped to the controller's own machine arrives: the fetch ran as the job account into a folder only root writes, and failed (cf01e6b)
- Software update for Claude Code is offered only when the version AerieOS installs is newer than the one on the node: it was offered whenever a newer one was out at its maker, installed the pinned version each time (stepping a newer program back), and came straight back (21c11bd) (21c11bd)
- A compose file that reads variables its env has not set yet (one shipped with an .env.example) is no longer called a mistake on the Artifacts view, with compose's raw warning lines after it: the row says which variables it needs set before it starts (659d3d7)
- The Artifacts view no longer names a picture kept in dist/ as the build last shipped (e51dd8c)

### Upgrading

- An install updates from 0.9.0-dev.6645 or later. One older than that, from a release that no longer exists, is told at start to install fresh with a new /config, and nothing of it is changed (653d7a8)
- A signing key or a kept git token still sealed in the format from before the vetted cipher is no longer opened: its row says so. Unlock it on 0.9.0-dev.6665 or earlier first, which seals it again in today's format, or import the key again (28bae42)
- Your own startup hooks in config/startup.d stop running after this update until each is approved once under Controller settings, Startup hooks, where the Doctor also names the ones that wait. A container that is not started as root runs its hooks as before (49d63ea)

### Security

- The controller no longer runs git inside a space's tree for its status poll, the Containers rows, aerie work and the notebook's lookups, where a session's own git config could name a program for it to run; where a repository cannot be read safely the dashboard says so and runs nothing (d5d2cf1)
- A space made from an uploaded archive keeps the archive's history and drops its git hooks and every config key that names a program, which ran as the dashboard's account at the first commit (9c584e5)
- Push in the Git view sends the branch you are on and nothing else, whatever the repository's own config says a push sends, and a session's push is held back from main and master by name (9c584e5)
- A session's token keeps its account when it is renewed, lasts as long as it was given for, is renewed for a month at most, and stops when the account's password changes; a renewed one had come back held to nobody, which no account's roles limited and no account's removal ended (0c454b8)
- A password change signs the account's phone app out with its browsers, shuts its key store whichever way the password was changed, and aerie users passwd drops the account's sign-ins as the page does (0c454b8)
- The second factor asked on the Profile page counts wrong codes as the sign-in page does, and an authenticator secret the controller cannot open no longer stops a recovery code or a passkey from being tried (1bbdb0b)
- A session sees the nodes its own space runs on, where it could read every node's record; an account holding Accounts and roles: Write through a role of its own can give and write into a role only what it holds itself (3537a12)
- At start, the controller makes and writes its logs and its home's folders as its own account, where root did and followed any link that account had put there; on a machine of its own that made the account root (c4a572f)
- The install key and the publishing tokens are handed to the one startup hook that needs them and kept in no file, where every hook ran with them and a file nothing read held them (32d1f23)
- A node's agent holds every space name and file path its controller sends to the node's own workspace, so a controller that was taken over cannot have root on the node make or hand over a folder outside it (e19abf1)
- Linking, unlinking, moving a remote's address, switching a space's credential and testing its access no longer run git in the space's own tree: a session of the space could have had the controller run a program, or send a person's check to another address, through the tree's own git config (a72735b, 69b6100)
- A version read, a bump from the notebook, a release and a dev instance's build no longer run git in a space's own tree as the dashboard: a session of the space could have had a program run there through the tree's own git config, hooks or filters (6d2cbbf)
- Ending a session from the page ends the token it held when it was your last session on that space, where a copy of the token went on working for its remaining hours (e7bd962)
- The files AerieOS keeps under the shared temporary folder (a kept test fixture's address, the capture scratch, a session's folder on a machine with no home) are in a folder only your own user can write, and one somebody else put there first is refused; another user of the machine could have planted them (d2bf4b6)
- A node's agent sends a shipped image or an instance's data from the file it opened as the account the folder belongs to, never through a link put at its name after the check, where root could be made to send one of its own files to the controller (45592c0)
- The key of a node's relay, which carries its terminals, file requests and VM screens, is kept in a folder only root reads on the node's own disk; it was in the data store, where the job account, and on a share that maps every account to one the session account, could read or replace it. Each node makes a new certificate when its agent updates, and the controller takes its fingerprint by itself (8ed5b4e)
- Clearing a node's build caches removes folders of the cache store only: a flag of the job that nothing sent removed folders in accounts' homes as root (6ae41f6)
- A terminal is opened for the one space its request names: a request naming several, or one whose space read differently once its node was taken off, was checked as one space and could be given a session token for another, which the node's own check then refused; the controller refuses it now (19c297d)
- Every startup hook in config/startup.d runs only once an administrator has read and approved it, root or not: one that was not a root hook ran unapproved as the controller's account at the next start, whoever had put it there, and could have asked for a root hook's approval itself (49d63ea)

## 0.9.0-dev.6665: 2026-11-30

### Added

- An install is counted, unless you switch it off: once a week a controller tells aerieos.org which release it runs and its edition, once on its first start on a release, and once where an update did not come up. Nothing that names the install, its people or its spaces is sent, and no address is kept. Count this install, under Controller settings, Update checks, switches it off; first run says so and docs/privacy.md says exactly what is asked. Upgrading: an install that updates to this release is first counted a day after its first start on it; switch Count this install off within that day and nothing is ever asked (433aea7)

### Changed

- A first boot whose controller does not answer prints the service's last lines on the machine's console, where it had only named the command that would say why (442ab7c)

### Fixed

- Check for updates on This controller shows what it found at once: the Updates section stayed on its old line, with Update dead, until the page was loaded again (580107e)
- A controller installed on its own machine knows the newest release again two minutes after a restart: it used to forget it and not ask until its weekly check, so Updates said not checked yet, the bell had no row and the update window nothing to apply (2330382)
- On the dev channel Updates no longer says no published release beside the dev build it names (e9e5fb2)
- aerie version follow answers from a session on a node: it ended without a word there, having asked for the space's repositories in a way only the controller could answer (2340502)
- Log in a container's menu says Log again: on every card it was drawn as a spinning ring with no word (a314a38)
- The nginx AerieOS runs keeps no log of requests, as the privacy page says: nginx's default had written every request, with the address it came from, to the container's log (97d7b4a)
- The Updates head says up to date on the dev channel too, where it stayed empty (3343446)
- An aerie verb typed on a node with no sign-in says so and ends, where it went on to wait up to ninety seconds for the controller's refusal (4dbbf71)
- On a phone a yes or no setting's default pill sits beside its label, where it had stretched across the form on a line of its own, and the Vetted catalog's address takes the whole row (20ad232)
- A new machine's controller starts on its first boot every time: now and then it refused to, at that start and every one after, taking its own empty state folder for an old build's, and the dashboard never answered (689c857)

## 0.9.0-dev.6645: 2026-11-29

### Added

- Connected services in Controller settings: every credential this install holds for an outside service (a space's own git token, a model router's provider keys, the tunnel's and the mail server's), whose it is, who added it and when, when it was last used and when it expires, each opening where it is set, with Forget for an administrator (6336f51)
- Your coding agents on Profile: each agent's sign-in on each node you may sign in on, with Sign in run right there and Sign out (6336f51)
- A node's own room on its page, under Sessions: the disk it keeps free, its memory warning and a container's default memory, blank for the install's values in Controller settings (6336f51)
- Your time zone on Profile: the hours of your quiet windows on the bell and the times every browser of yours shows, unless a browser picks its own in the gear's menu (6336f51)
- Every node's page says how many updates wait for its system's own packages, the security ones among them and a restart asked for, and the bell says so for every node, where it did for the controller's own machine alone (6336f51)
- Gradle builds into, under a repository's Build and test: the node's own disk (the default) or the repository's tree (6336f51)
- Kubernetes tools in the Library: kubectl, Helm and kind, installed on a node as one toolchain with every download pinned to its publisher's checksum (1fba7b9)
- Clusters, under Machines beside Nodes: a Kubernetes cluster added once from its kubeconfig, its credential sealed and never shown again, each with its version, nodes ready and namespaces, and Test, Rename and Forget; a new Clusters area on the Roles page says who may (c3d41b6)
- A Deploy section in each space's settings once a Kubernetes cluster is kept: its environments, each a cluster, a namespace AerieOS makes ready there with a deployer that reaches that namespace alone, the registry its images go to and when it deploys (dd10fda)
- A Deploy area on the Roles page for who sees a space's environments and who deploys to them; every space owner holds it, and Clusters can be given cluster by cluster as Nodes is node by node (dd10fda)
- k3s in the Library: a one-node Kubernetes cluster on a node, kept out of nginx's way on 80 and 443, and added on the Clusters page with one press (ad49655)
- A space's Deploy section says what each of its repositories deploys (a Helm chart in deploy/chart or manifests in deploy/k8s), and Draft from the compose writes a chart from a repository's compose file into its tree for you to read and commit. A deploy builds the image from the commit picked, sends it to the environment's registry, your git host's, or straight into a k3s cluster this install runs, and rolls it out with a token made for that deploy alone (91f3126)
- A Kubernetes view in a space's notebook, under Ship: each environment's workloads with how many are ready, the version running and where it answers, their pods' state, restarts and node, Deploy, Roll back, Restart and Scale, and a pod's log in the dock; everything through the environment's own deployer, so it sees and touches that namespace alone (c66d1e0)
- A session reaches its space's Kubernetes environments with aerie k8s (what runs, a pod's log, deploy and roll back) through the controller, which keeps every credential, under a new Deploy to Kubernetes setting that is deny until you change it; an environment marked production always asks you first. Environments that deploy on a push or on a release now do, a stuck or short environment is a row on the bell until it recovers, and Home counts your clusters ready (a4702d1)
- The Clusters page says each cluster's CPU and memory in use where it reports them, and the Doctor warns about a cluster that does not answer or whose certificate is about to end (808d205)
- A space can run a Discord server: connect its bot in the space's settings, and the Discord view pulls the server into deploy/discord.yml, plans what applying it changes and applies it; agents do the same with aerie discord under the new Manage Discord setting (42ca615)
- The bell and This machine's Image say when the system's own root has shown a block that no longer verifies, until an update has written the slot again (3032fb6)
- An approved ask's row in History opens what it okayed: a push's flagged lines, a container's compose file or a release's new notes (e457254)
- aerie forge owed lists what a repository's git host settings owe its own workflows (a required reviewer on each environment a job is gated by, no repository-level secret standing in for an environment's, a tag ruleset, outside contributors' runs approved first), and aerie version release refuses while one is owed (913cd44)
- aerie diag log reads the controller's own log whole: the dashboard's output, the boot log or Docker's, this start's or an earlier one, the last lines or those holding some words, redacted as the rest of the diagnostics; on a node, aerie logs reads it the same way (92cc568)
- A tool pack can say it cannot run from a network share (install.local_disk, one sentence): a node whose toolchain store is a share keeps that tool on its own disk, and an install that times out on such a store names the field (3d9db43)

### Changed

- Every theme has more presence: the dark halves are lighter, the light halves darker so cards stand off the page, and accents and the status colors are more saturated, each still readable at 4.5:1 or better (f392d26)
- Pushing and On the git host on a repository's Permissions view are that repository's own when set there, the space's settings holding the default for the rest; a change on one repository of a space no longer changes the others (19a792a)
- The rail's Settings group is named You, holding your Profile, and the CI runner page is under Machines; its old address still opens it (f384f53)
- A node's Repositories section lists Spaces, and Settings there opens the space's own settings at its Nodes (6336f51)
- On an install with a machine of its own, Updates and the update window are on This controller beside the older versions kept, and Controller settings says where they went (6336f51)
- A space's settings say which nodes' model routers it may use, each opening the router's page where it is granted (6336f51)
- A space's color is each person's alone: the color a space's settings held becomes the own color of every account that had picked none, so no card changes (6336f51)
- Starting an agent takes one press fewer: the model and effort sit under the agent in Start agent's menu, kept as you change them, and New and Resume start at once (2147c56)
- New space asks for its first repository straight away, named for the space; Cancel leaves a space without one (ae01009)
- A hosting-only node's Library offers only the services and apps it runs, and says where toolchains, coding agents and tool packs go instead (4321767)
- The container template's secrets folder, where the first start makes the install key, defaults to the system share instead of appdata, so a backup of appdata no longer carries the key beside what it seals; an existing install keeps its folder (44f56aa)
- The install key's name from before 0.8.0, SIGNING_SECRET, is read no more. Upgrading: an install that still sets it rather than INSTALL_KEY stops at start and says so; rename it INSTALL_KEY in the secrets folder (4e2e2e2)
- Placeholders and the green state pills in light themes read at 4.5:1 or more in every theme (1ef1f0b)
- The bell, the Doctor and the gear take the keyboard's caret in when opened from it and give it back to their button on Escape (a30bc53)
- A space's own settings no longer open on a General section that held one line; the space's id is a line under the title (381ebc6)
- A session fixes a bug it meets in a file it is already changing, in its own commit, rather than only filing it; and where a space's setting lets a change asked for interrupt a test run, a question or research no longer does (97291e6)
- aerie roadmap step mv moves a step to a place on its own item in one move, where it was refused and took one move per place (af1c7a5)
- Every form is laid out one way: labels over their fields, two columns at a desk and one on a phone, and its buttons under the fields, ending where the fields end (032968a)
- On a phone, forms and rows of controls run to the screen's side margin, the same edge as the buttons beside them, so each page lines up on one right edge (47c7ee3)
- A move pulled from the old controller's address needs both controllers on this release or later. Upgrading: update the old controller before moving from it; a bundle file kept from an earlier build still lands (d8ff7a4)
- The warning color on every dark theme is a warmer gold (e5105b3)
- A dialog's title is a band in the same voice as the pages' sections, no longer small capitals, and the page behind a dialog is softened in the theme's own color rather than blacked out (151147d)
- Dialogs lay out their fields on the same grid as the pages: a new space's name beside its version, a container's name beside its space, an account beside its person's name, each label over its field (d5f6edb, c02819b)
- aerie version release refuses a pre-release on a commit no release rehearsal passed on, in a repository that has one, and says to rehearse it first (f9d77fc)
- A repository's git host settings are drawn in its Settings under Repository, where the chain on its card and its menu now lead, and a space whose Authentication is Disabled says over its tokens that pushes are off (bf3b7c3)
- A page says what is news on one line in its head, a card at a desk, the same on every page and a node's, where it had a row of tiles or a block of facts, and its other facts sit beside what they describe (27a3891, b9d8698, cb225a4, 6f2809d)
- Each person's pushes, pulls and git host work on a space run with their own token alone, at the same time as everyone else's, and the Repository section says so: Your access token, each person's row saying their own work uses it, and Authentication as Off, Deploy key or Each person's token. Upgrading: somebody who had not given a space a token of their own, whose pushes ran with another person's, gives theirs under Repository in its notebook's Settings (87f5103)
- Where a repository links, its address, its Authentication, its deploy key, Link and Unlink are changed by the space's owner or AerieOS's owner alone; anybody else reads them under a line naming the owner and gives or takes back their own token (87f5103)
- A picked row in a list (a settings section, a user, a role, a commit) is lifted with a bar of the theme's highlight at its left, where the default scheme washed it brown (22e730c)
- nginx, the scanners and the model router open for Configure Read on their node, and a page read without Configure Write says so and draws no control, where every control was drawn and refused on the press (91409d8)
- On a phone a page's placeholder opens the one section the page opens on, where it stood every section open and folded the rest away as the page came, and a space's Overview opens on its first section (8c583d2)
- The bell and the Notifications page are two sections: Active, what waits on your answer (every ask queued, at the top in gold) and what stops work, none of which can be dismissed; and Earlier, where an ask moves once answered or expired, saying how it went, beside what can be dismissed and what the page said, with no gold, since none of it waits on you; the page's Clear history clears History and never Active (9c87cc5, 5173174)
- Every color scheme stands its cards off the page: the dark halves have a deeper page and brighter cards, the light halves white cards on a cool gray page with firmer edges and darker text, and buttons and fields stand further off their cards in both (5d68154)

### Removed

- aerie emu adopt is gone. Upgrading: an emulator made before each space kept its own phones, still in the account's ~/.android/avd, is no longer picked up; aerie emu start makes the space a new one (3689ac8)

### Fixed

- A GitHub App's installation token, a longer token with dots in it since GitHub changed its shape in October, is taken out of diagnostics and the controller's log whole, where everything after its first dot stayed in them, and a push holding one is held (2e98d75)
- A controller installed on its own machine updates to a dev build from the dashboard, where its node's agent refused every dev build's tag (bcb63df)
- Just for you saved from a space's settings (model, effort, replies, questions, commit name and email) reaches every repository of the space, where it reached its first repository alone and sessions on the others started on the defaults (660d861)
- Times on Schedules, Audit, Storage, the Keys page, nginx's certificates, the charts and several settings ignored the time zone picked in the gear's menu, and follow it now (6336f51)
- Open on the Keys page's rows for a model router's keys and the dashboard's certificate did nothing; they open the router's page and the Network page (6336f51)
- aerie version rehearse refuses up front for what the release would refuse, such as a Fixed line owed or what the git host owes, instead of after a green rehearsal (34b1157)
- A release whose tag's push started no build on GitHub is said on the bell with the way out: withdraw it and release again (34b1157)
- Withdrawing a GitHub release takes the container image its build pushed too, unless people follow it by another tag (34b1157)
- A Library entry's page stops reading when it is left, where each visit while something installed added another read every three seconds (1dbdbee)
- A new space's progress is read once a second, where Abort could set two reads going (1dbdbee)
- The Windows companion takes a later dev build, where it stayed on the one it had (05cbf12)
- A space's own git token, kept for its background work, is no longer moved into its owner's key store at a restart (84e4929)
- A job's row on Jobs tells a screen reader the job and where it stands, then what pressing it does, instead of only that it opens a log (88e710d)
- A space of several repositories showed its first repository's id in its settings as the space's; and on a phone a section's chip over the settings opened that section while the one open before stayed open (381ebc6)
- A space's settings name every section in the bar over them, People, Nodes, Discord and Running sessions included, which had no chip because they show once their reads land (85b5aa5)
- Sessions' aerie verbs: capture shot photographs a file:// page; changelog add asked from a worktree the controller cannot see is refused instead of written into the space's own directory; a push or a signing from a node waits while the node's copy is still catching up, and a refused push says to run it again rather than naming a page only a person can open; map find lists a page's variable beside a function of the same name (415d244, 3ceccb5, 929fb3e, bacefa1, fe05ed5)
- A push policy picked on Permissions and not yet applied is asked about before the notebook is left, as the git host's picks beside it are: it was dropped without a word (548df93)
- A space's Running sessions row lines up with its section: its End ended 16px short of the section's other controls, and its name stood in from the label over it (1c39f1f)
- With the Library and Installed side by side on two nodes, a press on one (Install, Remove, Check for updates, system packages) goes to its own page's node: it went to whichever page had read last (b224b83)
- A node that enrolls, is drained or stops answering while Storage, nginx, Files or another page of its group is on show is said so in the group's header there; its picker and state pill kept the old list until the Nodes page was opened (c98e872)
- A star, group, lock or color set on a space no longer goes back for a moment, and a group's chip pressed meanwhile no longer returns to All, when the page takes on another browser's tabs or closes an ended session's tab before the save is answered (4d33761)
- New space no longer offers a hosting-only node as the space's own node, as a space's settings never did (5231207)
- A toolchain whose install fails on a node no longer leaves its folder behind as an install that did not finish: the node agent's version check ends everything it started when a tool does not answer, where a script-based tool such as Flutter left a process running that held the folder open (67ca12f)
- On a phone the Containers page in list view stays inside the screen, and a container's image named by its id alone shows its first twelve characters, where a long image id made the page scroll sideways (03ad3f9)
- aerie git policy says a space can push when the controller holds its token, where a space linked to its git host since the credential helper changed was told it held none (9ced03a)
- A session whose coding agent ends on its own is shown as ended, with Start offered again, where its space went on showing it running until Restart was pressed a second time (2bcb03e)
- A session's push from a space whose Authentication is Disabled is refused at once, saying where to turn it back on, where it ran for minutes saying nothing and aerie git policy said to link the space again (bf3b7c3)
- A space's git host settings no longer list the token it uses a second time as another to use instead (bf3b7c3)
- A list narrowed by a chip no longer draws rows over each other while it changes: what leaves goes first, then what stays slides, then what arrives fades in (f440cd4)
- On a phone in Safari a toast over a dialog sits just above its buttons, where it floated 16px above them (26f9850)
- On Safari a read the controller does not answer is said in those words, where it said Fetch is aborted (743a9e8)
- A node's uninstall leaves alone an account that was there before AerieOS, and the shell running it, and keeps the port 22 rule and the hosting firewall working when they stay (3434533)
- A session on a node can no longer bring another space's CI logs into its view by naming that space's repository in its own git settings, nor have a worktree made of another space's repository (bcef718)
- A node makes the folders a session's view lands on through no link the session left, and a space's tree mapped to its person's own account is no way to root (fab6a16)
- A VM is refused a device the host needs: its LAN card, the disk controller it boots from, a card in their IOMMU group, or a USB device it uses (a6b040e)
- A backup of the controller's state is refused onto a disk that keeps no file modes (exFAT, FAT, a share that gives every file one), where its secrets would be readable by anyone there; any other backup there says so (0eff3a2)
- The array's mover copies a share's files a folder at a time through folders it holds, so a folder swapped for a link while it moves takes nothing anywhere else (0fabf35)
- SnapRAID keeps its catalog on each data disk in a folder only root may write, where a link planted beside it on a disk anybody could write was followed as root (a524955)
- A CI runner's registration and removal tokens are no longer on its command line, where any account on the node could read them while it registered (1836c4c)
- Adopting an old system's ZFS disk refuses a pool whose name reads as an option, and mounts only the pool's datasets under its own place, where one whose disk named /etc was mounted there (830692f)
- A pool imported from another machine comes back after a restart by its own number and without force, a destroyed pool is no longer imported again, and this machine's own pool from before mounts only its datasets under /mnt (202a7de)
- Adopting an old system reads its images and folders through no link and copies its VMs' TPM state with none, where an absolute link in them led to this machine's own files (bbd2cc0)
- An OS update from a folder takes the version the image's own release file names, and an older version than the machine runs is refused with the boot menu named as the way back (31d94b3)
- A verb a session on a node runs through the controller acts as the account the session works for, where the controller could not tell whose it was (faa0eb7)
- A node holding your sealed sign-in is no longer taken for signed out, which after an update made Restart ask you to sign in again (2144681)
- A sign-in finishing on a node shows on the page at once, where it waited for a reload (2144681)
- The arrows at the ends of a row of chips, the dock's line and a row of sub-tabs are drawn whole, where the row's fade dimmed their ring (6fb56c9)
- Switching between Full and Compact, or Cards and List, resizes each card smoothly into its new shape, where the boxes jumped to their new size half way through the fade (5b1789e)
- Everything that opens, shuts or sorts anew on the page moves: a list slides its rows to their new places (the Library's On this node after an update, Jobs, Containers, Sessions), every fold and every field a choice reveals slides over its height, and a detail beside a list no longer pops to its new size half way through its fade (cccd303)
- The Users page's roles use the account's whole pane and a long role no longer runs under the trash; an account added in another browser has its roles read, where the owner was told they were not theirs to give (07b38ad)
- aerie forge reads --body-file FILE into a pull request's or an issue's body, and refuses an option it does not take, where it made the pull request with no description and said nothing (ba0a41a)
- A release attaches the signed copies aerie sign made of its version, where it passed over them and attached a debug build of the same files alone, which does not update an installed release; its output names each file it attached (5811a5f)
- A space linked to its git host before AerieOS moved to /opt/aerieos no longer reads as Authentication Off, and its pushes are no longer refused for it (df45793)
- Dismiss on the bell holds for a release missing its files, a space left beside its repository and a space whose git access went, where those came back on the next read (7038df4)
- The Containers and VMs pages group by space: a space of several repositories is one group and one chip, each row naming its repository beside the space, where each repository stood apart and was called a space (538b294)
- A session in a space of several repositories runs the aerie verbs its space allows in another repository's tree too, where the coding agent's own check had refused them (a357339)
- Trash on the Files page, pressed in a place nothing was deleted from yet, says nothing has been deleted there, where it said the files could not be read and left nothing to press; a folder deleted or moved while it is on show keeps the places and the way back up too (415214b, a3f4604)
- A space's chat no longer shows a coding agent's own subagent report as something you asked: its hand-back was posted under your name, 800 characters of it, and became the session's task line (9bbac5d)
- Flutter installs on a node whose toolchain store is a network share: the node keeps it on its own disk, mounted at its place in the store, where its install waited fifteen minutes and failed because the share refuses the lock Flutter takes (8f5f0c5)
- Analysis shows a node's scanner findings on an install that still has old reports in the host's /reports folder: an old report of the same file name took the node's out with it, and the page said no report parses (1311ac3)
- A controller moved by pulling its bundle from the old one's address says where it came from and tells the old controller it landed, where the old controller has no hostname of its own (bf34081)
- On a phone, the Images and volumes status line is set in with its buttons, a mount's state on a node's Storage is a pill with its reason said once, and an opened line in the Containers list has room over its card (56ef0eb)
- An install, an update or a removal pressed on the Library or on Installed goes to the node that page shows, where the two pages had been left on different nodes (5b96588)
- aerie map find and show answer for a method named with its class, and who-calls names the right caller after a template nested inside another's (05fe7ef, 2cf0571)
- The address #/build/entry with no entry named lands on the Library, where it left the page that was on show (e25e023)
- Secrets still sealed in the older format (git tokens, the settings' secrets, two-factor secrets) are sealed again in the current one at the first start on this release; before, only signing keys were (a38cce1)
- A browser that drops its connection in the middle of a request no longer writes a traceback into the dashboard's log (aa50b21)
- A session on a node can use Flutter: it lists and runs it, and what Flutter writes as it runs lands in the session's own layer (7310225)

### Security

- A fresh install's first account can be made only for 15 minutes after AerieOS starts, and only from its own page, so nobody else on the network or another site's page can claim it first; restart AerieOS to open it again. A restored backup or a landed move no longer brings startup hooks back live: they are kept as startup.d.carried (a3fc1a5)
- A root startup hook in config/startup.d runs only once an administrator has read and approved it as it is, under Controller settings, Startup hooks, and a shell on the controller itself is an administrator's: anything that could write that folder (a shell opened by anybody with Terminal Write on a space with no node, another container sharing the user id) could otherwise become root at the next restart. Upgrading: approve each *.root.sh of yours under Startup hooks once; until then it is skipped, and the start says so (59e9c37)
- Signing in can no longer be sent on to another site or carry a header of its own, adding a second factor beside one asks for it first, and another site's page can neither sign you in nor out (8b32dc5)
- A bare-metal controller's update never moves back to an older release (05cbf12)
- An Android APK is signed only for a release's own tag, and, where the release's workflows ask for an approval, only from a run a person approved (52a7707)
- The Windows companion checks an update against the release's signed list of files with keys it carries, not on the controller's word (189cb11)
- A request to a node's terminal, files or a VM's screen is signed with a key derived from the node's token and held only in the controller's memory, so a copy of the controller's data opens nothing on a node (5e837d6)
- A copy of a node's token is handed only what the node was given already: a fresh session token only for an account whose terminal was opened there, and a runner's registration token only to the job installing it (45fbb6f)
- A dashboard served under a Let's Encrypt certificate sends HSTS, and the Doctor says when someone signed in over plain http from outside your network (2bb02ee)
- The Windows companion keeps the controller's key (or its name's certificate) from sign-in and refuses another after (2bb02ee)
- A release's container image is signed with cosign by the release's own build, and the container edition checks once a day that the registry serves the image its signed release names, saying a difference on the bell (858004a)
- An install that ships the catalog's freshness key holds the vetted catalog's index to the catalog's weekly statement that it is current, and the Doctor says one a mirror or the network keeps answering after it was replaced (1ee8258)
- The compose folder is mounted into the controller read-only, so the controller can never rewrite the compose file or the .env the next docker compose up reads (8831f48)
- The Android app trades your password for a token of its own at sign-in (asking your authenticator's code where you have one) and keeps only the token, which Profile can sign out; at an https address it holds the dashboard to the key it met at sign-in, its terminal included (412aad1)
- A node's cache of source snapshots is root's own folder, and root follows no link an account left on the way to a job's source: a space named snapshots was handed that cache, where a job could aim root's next download at any file (010e254)
- The deploy-key helper refuses a key store that is not root's alone, so a folder another account put in its place is never read or written as root (0be8bd9)
- A move's pull is proved with the time it was asked, good for five minutes by the old controller's clock, so a proof read off the wire cannot be sent again later. Upgrading: the two controllers' clocks have to agree to within five minutes for a pull, and the page says so when they do not (753c561)
- On AerieOS each slot's root is read through dm-verity against a hash the slot's own initrd carries: a root changed or damaged on the disk is refused at boot in words, or read as an error, and never used; an update holds the new root to that hash before it writes the other slot and again as the slot reads back (881bc5e)
- A move's bundle says which pack it is, and a new controller pulling one holds the old controller to the pack it made for that pull, so an older pack of the same move cannot stand in for the newest (d8ff7a4)
- Rust installs one fixed toolchain version, the one its row pins, in place of whatever stable is that day, and the install fails if what rustup fetched is not that version's own list of files (462b32b)
- Claude Code is installed from a pinned build that AerieOS fetches itself and holds to its release's checksum, where the vendor's install script always fetched and ran the newest build first (0e8e725)
- Each role is asked of the space or node its action reaches: a role on one space no longer reaches nginx, the scanners or the model router on any node, every space's containers, other spaces' bins, notebooks and code, or a shell on another space or at /workspace, which reaches every space; Accounts Write no longer makes administrators, an administrator no longer changes the owner's account, a role no longer puts somebody on a space only its members may join, and a session does no more than its account, a removed account's sessions ending with it. A role that read a space's notebook and code through another of its areas there is given Spaces Read by the update, so it reads what it read before. Upgrading: on the Roles page an administrator gives Configure on its nodes to a role that ran nginx, the scanners or the model router through Containers Write on a space, and Terminal Write Everywhere to one that opened shells at /workspace (2dbd56d, 7a941b1, a15c5dd, be1ba3e)
- Installing, updating or removing a toolchain runs AerieOS's own steps with the system's tools, never a program an earlier pack put ahead of them on the PATH (65d56cb)

## 0.9.0-dev.6168: 2026-11-23

### Fixed

- A second container's rebuild that finds new settings in its repository's .env.example rewrites its own env, where it wrote over the main container's and lost its values (573a04c)
- A button whose work ends as the page redraws it loses its spinning ring, where Measure now and Check for updates kept spinning until a reload, and the doctor's ↻ keeps its symbol after a run (48a51cd)
- A build, a test run or a command on a node with 4 GB of memory or less starts once a quarter of its memory is free, where each waited five minutes, and inside a container its own memory limit is what is counted (89918bf)
- A job's log on a Mac node no longer starts with an error about /proc (446e66f)
- House rules written when the command was called bb say aerie, so a session is no longer told to run a command that is not there, and aerie status and the companion app say aerie too (21f6fea)
- A copy the browser refuses says so in one sentence, where a signing key's fingerprint was printed in the toast (a62ca92)
- On a phone a field too narrow for its hint shows a short one on every page, where it showed the first words of a long one cut off (843904d, 50c3a1f)
- AerieOS's own container image is offered as an update only by the digest its newest signed release names, and says so in one sentence when no signed release can be read, where the tag's digest was offered as it stood (c257dfd)
- A toolchain or pack that is checked by its publisher's signature reads pinned only where it names the version it installs, where one at an address with no version read pinned (1447036)
- The Library's Android app, VS Code extension and Windows companion are each the file named for the release they come from, where another file with the same start could be taken (af3417c)
- An imported catalog mirror is used only where it is newer than the catalog's own index, where after an update it could be used though older (a99a594)
- A node takes an OS update named by any pre-release tag, -rc.1 included, where only -dev builds were taken (3cac664)
- Dismiss on the bell and on Home's Attention card moves once: the row folds away and the line counting what was put away unrolls in after it, where the line popped in a moment later and the panel jumped (b49eac6, f0ab019)
- Pressing a chip in the Library no longer leaves a "Show more" with the last list's count inside the first card, and on a phone a row's version and other pills wrap beside its button rather than being cut off (d35603b)
- A node that takes only signed builds, behind a controller whose build is unsigned, says it refuses that build and why, with Update agent dead on its row, where it was told to press Update agent, which could only fail (93ca44e)
- A VM made on a node from an ISO uploaded on the VMs page gets its installer, where the node's fetch of the upload was answered with a server error (adca9f1)
- A node with no Android SDK shows each installed toolchain's version in the Library, where Swift read as a cut-off line of its own output, Go as its whole banner and Rust as present (3a374aa)
- A roadmap, bug tracker or other state file that cannot be read while AerieOS runs is copied aside before the next change is saved over it, where everything it held was lost (7d74c51)
- An ask waiting on the bell (root, a rebuild, a push) stays there however many phone commands other sessions run meanwhile, where twenty of them dropped it and its session was told there was no such request (41c47b6)
- An item being reworded, dropped or given a step on the Roadmap keeps its box and what was typed when a session starts or ends on the space, a chip is pressed or the list pages on, where each closed it (b5fd25e)
- A space's Running sessions names a Codex, Copilot or other agent's session by its agent, where it called it a shell and End asked about ending a shell (3e8e115)
- A page whose read never answers gives up after a minute and a half and reads again, where one stalled read stopped the page from updating until it was reloaded (4eb820c)
- Text typed into any form or dialog holds a controller update's reload, and the browser asks before the page is closed, where only a space's notebook, its settings and messages were held and anything else was lost (4eb820c)
- The Nodes, nginx, Storage, Library and Installed pages say a failed read with Try again beside it, where the page stayed one red line until something on it changed (4eb820c)
- The audit keeps a session waiting on an ask to one row for the ask and one for the answer, where its wait wrote a row every second and pushed older history out (91d9786)
- The Library opens at once when the vetted catalog cannot be reached, where it waited up to 40 seconds every few minutes to ask it again (45436ae)
- Keys or a message sent to a session on a node that is not answering are dropped after two minutes, where they were typed, Enter included, into whatever session had that name when the node came back (2b9a5be)
- A member held out of a locked space can still read its roadmap's, bugs' and memories' history, where the lock refused the reads as well as the changes (341ac42)
- aerie help TOPIC prints the briefing's topic of that name, where for map, build, tidy, capture, git and gpu it printed the verb's usage and the topic could not be read (bc5b5b7)
- An aerie verb waits for the controller as long as the controller may take to answer, where a change that landed after about three minutes was reported as timed out and a retry could make it twice (2b18d34)
- On a phone a Library card's Details and an Installed row's Open are a thumb's size to press, where each was a small line of text (7df06d9)
- A toolchain check or update asked for by name through the API marks only what failed, where every installed toolchain it named read as check failed on the node (51319b9)
- The release, nginx image and coding agent checks carry on after one fails in a way they did not expect, where every later check answered the stale result until the controller restarted (c87960f)
- A refusal from Rename, the version check choice or the VM network box on the Nodes page is said once, where it was said twice (d8ee1cf)
- aerie forge run dispatch takes --field NAME=VALUE as it takes -f, where it was refused (d330136)
- aerie root run rides out a slow answer from the controller, and one it cannot ride out says whether the ask was made and its number, where it ended on a bare timeout (48f699f)
- A root, phone or container ask that is too long names the limit, 40 arguments of 500 characters each, where it said only that it was too long (cd1b682)
- The Library stops reading every three seconds once it is left during a long install, where it went on until the install ended (4263dc0)
- What a role forbids on a space's Running sessions is said in the muted voice, where it was drawn in red (ef9be0a)
- The CI runner's refusal no longer names a source file in the line a person reads (dd1a540)
- aerie doctor warns when it cannot read the controller's key that nodes pin, where it said nothing (943508c)

### Security

- A session's aerie verbs and the helper that opens a node's terminals check the controller's certificate against the system's authorities where the node holds no pin, where they took any certificate (2c29486)
- A node refuses a signed bundle of its tools that does not say which build it is from, where one from before bundles said so could be served to it again (3cac664)
- The VS Code extension, set to accept the controller's own certificate, pins the controller's key at the first sign-in and refuses any other, where it sent your name and password to whatever answered (37b352f)
- A node locked to its own console refuses a console password set from its page, as it refuses every other system change there (48db2e4)

### Changed

- aerie roadmap lists an item a line with how many of its steps are open, and --full prints each whole, where the bare listing printed every item's details and steps (4c9a739)

## 0.9.0-dev.6094: 2026-11-22

### Changed

- Pressing something now shows its result straight away and the server catches up: a dismissed or deleted row folds away, a ticked roadmap step or closed bug moves at once, a filter chip lights and its list shows a placeholder, and a refusal puts it back with the reason. Leaving the page while a change is still saving asks first (d4422de, b85c911, ab04860, 1f1a8ba, db8e33f, 5694b7d)
- A button whose work is running shows a spinning ring in place of its word and never grows; a press that would wait behind a running job says it is queued and behind what, and one a running job blocks is grayed out with the reason beside it (fa921ac, 2175214, 09a4ba0, 6818031, b99ccb4, 8d3466b, b172743)
- Signing in after Sign out opens on Home, and the placeholder shown while a page loads is the page that then opens (0e6726e)
- The Library has no Abort of its own, and on a phone its Check, Add and Remove share the search's line (09a4ba0, 2175214)

### Fixed

- On a phone the Library no longer scrolls sideways now that the catalog's entries carry topics: its topic and order share their line, flush to its Cards and Rows buttons (b3c703e, a96a2f6, 5e75993)
- On a phone a group's tabs are whole: Machines' New VM and Enroll node fold into one + whose menu holds them, where they cut Installed short, and a tab whose feature the node lacks drops its word "not here" there, keeping its dimmed name; a Library row's long name wraps rather than ending in an ellipsis, the line saying what runs only on other systems ends in a link rather than a button of its own, and the Design view's new-page pickers fill their lines up to Add page (9408477)
- A release's red signing row on the bell goes once the release is deleted, where it stayed until dismissed (23ea37b)
- Down on a container's row says it is stopping on the click, and its Edit dialog left open turns editable once the container is down, where it stayed read-only until a reload (db8e33f)
- A container's env no longer says it started from .env.example when its repository has none, and its empty box no longer shows PUID, PGID and a time zone as if they were set (fecc77d, e015718)
- A node no longer runs out of memory and drops its sessions when a CI run, a build and an emulator run on it together: its GitHub runner is held to a share of the machine's memory (an installed runner takes it the next time it is idle), builds, test runs and the emulator are what the kernel takes first, ahead of the coding agents' sessions, a test run runs no more suites at once than its memory holds, and a build or aerie run started with under 2 GB free waits up to five minutes for room, saying so (d23a747, 29b2bb0)

## 0.9.0-dev.6054: 2026-11-21

### Added

- `aerie capture shot` and `reel` open a page in any browser installed (`--browser NAME`, or `all` for a shot in each) and as any device Playwright knows (`--device NAME`), with `--scheme` and `--set NAME=VALUE` for the rest; `aerie capture browsers` and `devices` list them (d8814eb)
- A controller you build yourself can sign its node agent with a key of your own: `tools/sign-agent.py --builder-keygen FILE` makes it, `--builder FILE` signs a build, and a node takes such builds once the key is added at its console with `aerieos-agent release-key add HEX` (up to four, `release-key drop HEX` takes one away) (2cb12d8, b898ba9)
- Pack format 5: an entry says what each of its downloads is held to, a sha256 or its publisher's signature under a key the entry carries, for one platform or all; a pack may declare that it downloads nothing; what an entry runs after its downloads runs with no network unless its installer must fetch the rest itself, which the entry says in one sentence. A toolchain's row may pin its download to a version and a sha256 for each platform, and an install then asks no vendor what is newest. An entry's Details page says in one line whether its downloads are pinned, and Look and an install's receipt say how each was held. What a package manager installs is held the same way: an entry says what it asks pip or npm for, each file of that set is a declared download, and its steps install from them with no index and no network. Every toolchain AerieOS ships holds what it fetches: the lint tools, the graphics tools, the document readers, speech, PyTorch, the file access server, the diagram renderers and the language servers install with no network from files pinned in their rows, and Playwright from pinned packages, with its browsers downloaded by Playwright itself (5ec3484, e32d1a2, 0f32645, 20e3daf, 34523c6, bc8373e, ca0df31, 73aca31)
- Test on a node's row also says whether the node takes what this controller ships: signed by the release key, its spare or a key added at its console, unchecked where its console allows unsigned builds, or not at all and why (6c78f2b)
- A catalog entry that moves to a newer pack format keeps the pin of each earlier one, and an install takes the newest pin whose format it reads: an entry no longer disappears for an AerieOS that reads only the older format. An offer in the Library says what its downloads are held to before it is added (45ea48c, 1d79f17)
- Controller settings says when the catalog's index in use was made (9875c09)

### Changed

- What pops up over the page stands out from it in every theme: a tour's card, the bell, the doctor and the gear menu, a row's menu, a help note, the phone's More sheet and a toast are a step brighter than the page, white in a light theme, with a firmer edge (c17c3ae)
- On a phone a toast shows just above an open dialog's buttons, where it floated over the dialog's words (1ee6913)
- The Library stays easy to get around however big the catalog grows: it opens on shelves (what is on this node, then up to eight of each kind with All N to see the rest), and a kind, a topic or a search is one sorted list that loads more as you scroll, kept in the page's address so Back and a shared link land on it. A Topic pulldown, Recently added and a Rows view are new beside the search, and what runs only on other systems is counted and shown on a press (fcf70a4, 208b302)
- Restart on a session asks once: the step where the model and effort are picked is the question, with no confirm after it (31f6b8b)
- A session's rebuild of a container whose compose file gained a service beside the app is a request on the bell that names the service, where it stopped as a failed job nobody was told about; Allow builds it and the same service is not asked about again (f2e1640)
- A space's notebook lists its containers on every node they are on, where its Docker view showed its own node's alone, and its Docker and VMs views narrow to one node with a band of chips when they are on more than one (c56e7a8)
- The page asks far less, and never twice for one press: Rebuild, Up, Down, Stop and an image update on a container just run, and when a rebuild's compose file reaches past its own folder or runs something new beside the app, both are listed in one question. Saving or applying a node's storage, installing a toolchain with its driver, and uploading over existing files each ask once. On a phone a question is a short sheet at the bottom of the screen, where it filled the screen (0dd3c86)
- nginx and the Scanners are services in the Library, as the model router is: Install on their cards under Services, and a row under Services on the Installed page, where Open leads to each one's page and Remove takes it off the node. Their pages moved from the Containers group to Machines (#/machines/nginx, #/machines/scanners); the old addresses still open them (4a1d05c, 2fc5855)
- Restart, End, Reboot, Shut down, a job's Cancel, Sign out and Disconnect are amber buttons; red is kept for what deletes or cannot be undone (7f00b50)
- On the stable channel a release is offered by its tag, whatever the pre-release flag beside it says (403d120)
- Toolchains install at a version AerieOS pins, each file held to its sha256, where an install asked the vendor for its newest and checked it against the vendor's own word at that moment: Go, Zig, the JDK, FFmpeg, the Kotlin language server, xcodes, LibreOffice and Android's command line tools are pinned whole; Rust, Python, .NET, Flutter and Android's packages install from a pinned program (rustup, uv, the .NET SDK, Flutter at a release's commit, sdkmanager) that downloads the rest itself, and say so. A newer version arrives as a newer pin, from the catalog or a release, and shows as an update. .NET installs from Microsoft's SDK archive, no longer from its install script, which nothing checked (fa9a1ee, 6d6f458, 8254ecd, 82ed514)
- A failed job's toast says why in one sentence; the whole reason is on the job's row and in its log (8a3c9c0)
- Docker apps come from the catalog alone: AerieOS ships no table of apps, so an app is added, fixed or re-pinned by a catalog commit with no release. A container already made from an app keeps running and keeps its Configure. With no catalog reachable and none kept, the Library's Apps say so (271fb5f)
- The bell's container-update row names a container made from an app or a service once its entry names a newer image (79a8209)
- A refused agent update, and a download that is not the file its entry pins, are each said in one line (aab77e7, b192d01)
- A release is refused while config/catalog-floor is older than the catalog's newest signed index, a release rehearsal builds the Android app on the hosted runner a tag's run uses, and the OS image's build fetches nothing from PyPI (9dcbc9f, 6dddc02, 81c8e92)
- A signature refusal, a stale agent's row and a pinned download each say one sentence (72925b6)
- A move or backup bundle from a build before its outer details were held, or one naming no state version, is refused before it lands, and a bundle is an .aeriemove alone (4df62ba)
- The static analysis scan's old schedule row leaves schedules.json. (bfe2989)
- A start no longer rewrites checkouts' credential helpers or a line of the home's .bashrc, and its banner names AerieOS; with no stable release, the bare-metal installer takes the newest published release (14aa76b, 1429a5b, f6a5ff3)
- Container, nginx and scanner rows name an image by name and tag, a toolchain row's failure leaves its digests to the log, and release, container and move refusals, the CI, cut-landing and switched-off pack rows, two toasts and the Doctor's lines are each one sentence with no commit, key or command (a471b89, 6c70b3c, 308bf8f)
- A node's root-off line, Un-enroll dialog, Updates fact, reused-token bell row, in-use toolchain refusal and agent-is-behind notice each say one sentence, with no key characters or commands; a switched-off pack is titled as switched off (aaa2257, 06cbd0a, 68c76fe)
- A toolchain row's failure is bb's error alone, and three more switches are honored only in AerieOS's source tree (e592c6c)

### Removed

- Upgrading: nothing updates from 0.9.0-dev.5641 or earlier. Install fresh, with a new /config, and add your spaces again from their repositories; a controller started on an older /config stops and says so, and a backup or a move from one is refused before it lands (41e85a7)
- Certificates are asked of Let's Encrypt alone. Upgrading: an install that set BB_ACME_DIRECTORY to another certificate authority asks Let's Encrypt (d6ab365)

### Fixed

- A node's CI runner that has updated itself shows as listening, where its row said not listening and asked for Reinstall runner while it took jobs (d02e808)
- The CI runner row on a phone reads Registered as NAME, where it said registered twice (b5c9e61)
- `aerie changelog add --bug N` names the commits that fixed the bug, where it named whichever commit was newest when the line was written (b11f332)
- Terminals: an Any model session starts where OpenCode is installed, where Linux refused it as not installed; a terminal with no space opens on a node that builds on its own disk; resuming a Claude conversation that is no longer kept says so; two terminals of one space opened at once both start; and a space's shell asks for your commit name and email as the other terminals do (80828f9)
- `aerie bug fix` on a node just after a commit waits for the commit to reach the controller, where it said there was no such commit (1fb767b)
- A node's Grok and Copilot sign-ins sealed there open with a terminal, as Claude's and ChatGPT's do: the controller kept only those two of what the node reported (3d9c03d)
- A stale mount's reason on a node's Storage section reads whole, where it ended mid-word (2a57da9)
- The catalog's check refuses an app description longer than the 200 characters its card shows, where the card cut it mid-word (6679086)
- The Git view's history shows a commit's subject however many branches point at it: two branch names and a count of the rest (e38c6ba)
- A page whose scripts never arrive says it did not finish loading, with Reload, where it said loading forever (5a53495)
- `aerie bug add --from FILE`, `aerie roadmap add --from FILE` and `aerie design edit` work in a session on a node (4eae63f, 460ba1c)
- A node whose report has one field in a shape the controller cannot read still checks in, that field left out, where its whole check-in was refused (93de515)
- Cutting a release keeps the commit each changelog line names, where it could rename a line to the change committed after it (c41fc43)
- The vetted catalog is read up to 20,000 entries and says when it lists more, where entries past 2,000 were dropped without a word (fcf70a4)
- A Library entry's page keeps its Install on the line with its name, where it stood alone under the node's name (39289c5)
- A node's agent keeps running when one of its checks fails, where one error stopped it, left its running jobs to read lost and could restart it every few seconds (304f18a)
- A node's settings file is saved one save at a time, where two at once could leave it unreadable and the node had to be enrolled again at its console (326f01b)
- A network share that stops answering no longer stalls a node: its jobs, cancels and keys go on arriving, its mount tries once a minute, and its store reads as not answering, where the node read as gone for minutes at a time (2d42812)
- A job on a node ends when its own work has, where a process it left behind holding its output kept it running for ever and held the node's agent updates (07cf898)
- A session left open across several controller updates keeps its guards and notices, where after the third update every hook failed and the session ran on unguarded, showing only that its stop hooks failed (64e3189)
- Updating a toolchain while a running program still has one of its files open goes through, where the update stopped with the toolchain removed and nothing installed (1a39710)
- A Claude session whose guards cannot be run refuses every tool and says to start it again, and a session that works a turn with nothing heard from its hooks is a row on the bell for its account and for administrators, where such a session ran on unguarded and nothing said so (2b8534a, 07fe564)
- Restart on a session waits for its node to end it, saying so with the seconds so far, and then starts it again by itself, where it gave up after half a minute and said to press Restart again (31f6b8b)
- The page no longer shows bare for a moment while its stylesheets load, its mark across the whole screen, in a browser that paints before they arrive (5c47982)
- A restarted session shows on its space's card at once, where the card said Start agent for a minute with the session running; and every repository of a space shows the space's session in its header (7f00b50)
- The node's name in a group header shows whole on a phone in Firefox and Safari, where it was cut short with room beside it (7f00b50)
- Install a tool pack under Agents may in a space's settings saves, where changing it did nothing (f033e43)
- `aerie phone status` says whether the phone is lent to the space it is run in, and by whom; those lines never printed (4dcc590)
- Changing your password while the controller cannot be reached says the controller did not answer, where the form said nothing (b09deca)
- A bug's Reported by and a roadmap item's Added by name the coding agent that did it, where they always said Claude (89cd7a2)
- A second session on a space (another slot, or another coding agent) is no longer mistaken for the first when its rule checks report in, which could clear the first one's working-with-no-word mark (944df11)
- aerie browser finds the store's Firefox where PLAYWRIGHT_BROWSERS_PATH names a folder that is not there or holds none, as it finds Chromium (3e5727d)
- Edit on a tool pack you added yourself opens that pack's dialog from the Installed page, where it opened Add your own with an empty address whenever Installed was opened by itself (741954c)
- A git host permission picked under Permissions and not applied yet is unsaved work: leaving the view or closing the notebook asks first, where the pick was dropped with no word (a3e8cba)
- A node's Enable or Disable that the controller refuses says so once, where it said it twice (bdce886)
- `aerie map` reads a method of an object written inside a call's own parentheses as the definition it is, where it read it as a call and gave what it calls to the function around it (6ec31d6)
- A space's card shows one face in a browser that draws without 3D acceleration, where its back showed mirrored through its front (2e5a823)
- A node that takes only signed agent updates is left alone by a controller whose build is unsigned, and its row on the bell says it waits for a signed build, where the update was sent and refused every two minutes (81e1355)
- `aerie toolchains status` and `aerie status` say a toolchain's folder with no program in it is an install that did not finish, where they listed it as installed (552b028)
- `aerie tool install NAME` installs the tool on the node the session runs on once a person allows it (or at once where the space's setting is auto), as the person who allowed it, and the request on the bell names the node; it only added the pack to the catalog, so Allow installed nothing and nobody was told. A toolchain AerieOS ships is asked for as the toolchain, and answers at once when the node has it. (7906bf6, 4fd4fea, 6e112a3)
- Your coding agent's sign-in on a node is no longer lost when a terminal is opened for you while a session of yours is running: the open put the sealed copy back over a sign-in the session had just refreshed, and the next session started signed out, most likely right after a controller update (b7b4aed)
- Controller settings' Vetted catalog said no mirror was imported even with one held (e5c3da6)
- A stick whose aerieos.env names BB_RELEASE_LINE is offered that line's releases and dev builds alone, where 0.10 was offered to a 0.9 stick (e7dabfb)
- The node agent saves its record under one lock every change takes, so a save never meets it half changed (f1857cf)
- Update agent no longer warns that a node's sessions end: they outlive the agent's restart (6414ccd)
- aerie toolchains check answers for a pack and every other catalog row, and offers its pin as an update (2bda815)
- Wiping a one-byte key or sign-in file no longer turns that byte to zero everywhere else in a node's agent or the controller until it restarts (ce35e43)
- The controller's own certificate loads in its container, where a certificate set under Connection had its port answer plain http to a TLS handshake (2d63f2d)
- Revert on a space's Build and test puts Tests run back, where Revert on Where it runs did and Build and test's own left it changed (96ca639)
- A toolchain whose first run of its vendor's tool outlives its time limit, as Flutter's can, is ended whole, where it went on holding its folder and every later install on that node was refused as in use (dd2ae86)

### Security

- A release's Android app is signed only from the release tag's own run, checked against the tag's commit, its workflow and its repository, and a release already signed is not signed again unless a person asks (`aerie sign release --again TAG --why "..."`); the controller signed an unsigned APK from any recent run that carried the right artifact name (af75b04)
- The vetted catalog refuses an index older than the one it holds, so an old signed index cannot be served again to bring back a withdrawn pack; a pack can no longer call itself official; and a pack kept from the catalog is checked against the signed digest on the second fetch too (7e45f30, baaacb0, 01fc389)
- A node's first agent is checked at enrollment: the Enroll script and the token-only commands carry the agent's digest and, from a release's build, its signature, and the provisioner checks both before the agent ever runs; a provisioner run again asks the installed agent before it replaces it; and enrolling a Mac, enrolling with a token alone and a bare-metal install's own node pin the release key as the Enroll script does. Upgrading: an Enroll script or command made before a controller update is refused after it, and says to make a new one (b647f3c, 7e20fa6, 1c78941)
- A node that pinned no release key pins it on the first agent update a release signed, and until then says in the update's job that nothing was checked; `aerieos-agent release-key none` at its console is kept as a choice and such a node pins nothing by itself (2f92f38, bdaa07f)
- A release carries a signed list of its files (`SHA256SUMS` and `SHA256SUMS.sig`), and every way an install takes a release checks it: AerieOS's own updater, the installer, the stick maker and the Library's downloads refuse a release whose list is unsigned, signed by a key the install does not name, or does not name the file. A dev build's list is signed by the release's build once its Android app is attached; a stable release's by its key's holder alone, with a key no build holds. Upgrading: a build from here on takes no release made before this one, which carries no signed list (7082b31, 262610e, 59e6132, 5695024, 81dae95)
- The key that signs a release's node agent is read only where a release tag is built, and a tag whose agent comes out unsigned fails; every file a release's build makes carries a build attestation, the Android app is held to its signing certificate, and the image a release publishes is named by its digest in the signed list, so the Containers page says when the registry's tag serves an image the newest signed release does not name (5695024, a75984f)
- A node that pinned the release key takes the whole bundle its controller sends (aerie, its library, the toolchain recipes, the publishers' keys, the session hooks) only when every file in it is the one the release signed: a changed, missing or added file is refused by name, the node goes on with the bundle it had, and the bell and the node's page say so. A person's tool packs and the catalog's newer recipes ride beside it as their own files. A node whose console allows unsigned builds, or that pinned no key, takes it as before (096fc53, c89ce33)
- An imported catalog mirror also answers when the catalog itself answers an index made before the mirror's, so what the mirror's index had withdrawn does not come back (b9b41c9)
- A coding agent's install is held like any entry's: its recipe declares what it downloads, each file held to a sha256 the recipe carries, and nothing is piped from the network to a shell. Copilot CLI and Grok Build install at a pinned version; Codex CLI, OpenCode and Claude Code run their vendor's installer from a pinned copy, which then downloads the agent itself, so an install is refused on the day a vendor changes its installer until the pin moves (f7082f0, 6b62454, 76d0a35)
- A node's door for SSH (cloudflared, Tailscale) installs from a source its package manager verifies, the vendor's signed repository with its key carried by the provisioner or the distribution's own package, where it was a download checked against nothing and a script piped to a shell; a system with no verified source for one says so. The NVIDIA container toolkit's source is held to a key the provisioner carries. A CI runner's download is held to a pinned version and sha256 before it is unpacked (abdff8d, 31eb602, 7d7d1ef, e8d9851)
- A container image is named by its digest. The model router, nginx and the scanners each run the images AerieOS names by digest, no service asks a registry what is newest any more, and Update on such a container means its entry names another image, shown by its short digest. A catalog app written in pack format 5 names every image by digest. The scanners run an image that already holds each tool, where one ran pip at every scan (25dc82f, fb4f20d, 3237ffe, 5767b92)
- A coding agent's pinned install runs with no network on a node whose agent is root: the agent makes the cut itself (bc55040)
- A node talks to its controller over TLS under the controller's own key, which it pins when it is enrolled: the Enroll script and the token commands name the controller as https with the pin, and a node enrolled over plain http moves by itself once it has updated. The controller keeps its key when its certificate is remade, so a renewal cuts no node off. A node that cannot reach its controller over TLS stays on http and its row says so (a1c04e5, 1deaead, 41bb6ad)
- A node that pinned the release key pins the spare key by itself, from a statement the release key signed: no Enroll script is run again for it (3f2101e)
- Nothing a node or the image sets up takes a key or a tool from the network unchecked: Docker's package source on a node is held to a key the provisioner carries, and the image's package sources, its build tools and linters are held to keys and pins in the tree (b2f1869, 61dcf7b, 3999b5a)
- An app's compose file is refused when it uses an anchor, an alias, a merge key, a tag or a mapping in braces, or names an image anywhere but on an image line of its own: what Look shows is then what Docker runs (babb869)
- A release says the oldest catalog index it takes, so a new install is not handed an old signed index with its withdrawn packs back (ba3ce80)
- A controller that starts without the install key its TLS key was sealed under keeps that key and waits, where it made a new one that every node then refused (88f30c1)
- A catalog's newer recipe for a shipped toolchain or coding agent is taken only where its downloads are held to as much as the shipped one's, each one taken is in the audit, and a recipe that hands its vendor's installer to a shell is refused (02a0457)
- A pack's layout can no longer set a loader's, a shell's, an interpreter's or AerieOS's own variables, and a system package's name can no longer be an option or carry apt's remove suffix (be671fa)
- An update on a machine of its own takes nothing while the install names no release signer (67508b9)
- The controller's image installs Playwright and web-ext from a committed lock with no install script run, is built from a base image named by its digest, and takes noVNC as a pinned row; an update on a machine of its own replaces the copies an earlier install took by name (8b68194, fc0dea5)
- A dev build's tag is refused unless its commit is on main or a release's branch, a release's Android app is built on a hosted runner, and the image tags people follow move only onto a published, sealed release's own digest (2a1ed22)
- A node's root agent runs and follows nothing its jobs account owns in the toolchain store, and an installed coding agent is read out of the session account's home by that account (ddf268c, 252af80)
- On a node, a recipe's system packages, a runner's slot, a system job's network, pool, folder and backup values, the store's path and the controller's address are each held to their shape before root uses them (8f7ba08, 6ca6866, 7d869ac, 367c095)
- The installer checks a download with the system's own tools and a keyring made for that one check, and puts a declared download only inside its pack (4b7ebd8, 7cc7ad2, f4fa9c8)
- A node that trusts the release key takes no signed agent older than the one it runs unless its console says aerieos-agent older on, pins only the key an update's signature is under, follows a controller's move only under a key, and asks a pinned controller for no hostname, so a certificate for that name does not cut it off (f5ac401, a607d96, 092f1a8, 8be13f5)
- The provisioner run again on an enrolled node fetches its agent under the node's pin, and the file explorer reaches a node's own folders by name and none where the node's console turned root asks off (e307631, e9f9147)
- A signed toolchain that names its version installs that version and no other (71c92ac)
- No app, stick image or OS update is taken while the install names no release signer (b75c9e3, 6c79d59)
- An account that pointed a folder of its home at another account's no longer has that account's sign-in sealed as its own (690699a)
- An install step with no network keeps none of the jobs account's other groups, docker's among them, and a toolchain's version is asked of the file the census looked at, never as root of a file an account controls (7747599, bda6dfc)
- An app's compose, from the catalog or of your own, may use only keys that reach nothing of the machine past its ports and volumes: added capabilities, devices, the host's or another container's namespaces, a loosened profile, extends, include, env_file, and an external or host-bound volume are refused (1756f4a)
- Node.js and Swift install the version their row names, held by their publisher's signature, and tools/pins.py checks and moves it; Node.js offers no musl build, since its publisher signs none (3172324)
- A pack can no longer set a variable that loads code into, or redirects, the tools installs are checked with, and the installer's checks run on the system's own tools with none of a pack's variables (2f611dd, 5bd6b91)
- A pinned node refuses an older release's signed bundle and an older spare statement, a pinned coding agent holds no link that leads out of its folder, and a backup is refused where its folder in the destination is a link (1fc73b6, aac7787, 052c587)
- Test seams are read only in AerieOS's source tree: no variable in an install's environment changes who may sign a release or which programs run, and a bare-metal controller's own node reads none of the installer's (ca6c47a, c09384a)
- The release's signing jobs read where a release may be cut from on the default branch alone and match branch names whole, the Windows code-signing certificate is read by a tag's run alone, and the Android app's dependencies are held to their sha256 (8960dd0, dbb6dcb, 049144e)
- The .NET MAUI workload installs with its packages' signatures checked (9bab719)
- An agent update that cannot check itself on the node is refused, not installed without a way back (3a9a3b5)
- A node's terminals, files and VM screens open over TLS alone: the controller opens nothing on a node with no certificate, a node with one refuses a plain request, and the node's row says why (f9ef449, 097f5d8)
- A node with no cryptography library seals no sign-in rather than sealing the old way, and says so on its row (c8e6dd0)
- A storage backup copies only into a folder root alone may write, and a link left at a run's name in the destination stops the run instead of taking root's copy elsewhere (6dfdf25)
- A toolchain's installer, steps and verify start with none of the variables another pack set for every job, a layout's own value is set only where its toolchain is installed, and a pinned repository's check reads no account's git configuration (a89e37e)
- A pack's install steps cut from the network no longer reach the system bus's or the resolver's sockets under /run, and a cut that cannot cover /run is counted as run with the network (7d16922)
- One account can no longer freeze every account's sign-in pass, or the node's hello, by leaving a FIFO where root writes in its folder (e82e424)
- File work in an account's folder on a node is refused where the node cannot do it as that account, where it fell back to root and could follow a link the account left there (ccefa6f)

## 0.9.0-dev.5641: 2026-11-18

### Added

- Pack receipts: each pack install on a node records the manifest commit, the time and the sha256 of every file it placed, and the Installed page says when a node's copy differs from the manifest kept now or from another node's. A pack installed before gets one at its next install (3777ced)
- Pack format 3, declared downloads: a pack lists each file its install fetches with its sha256; AerieOS fetches and checks them first, then runs the install steps with no network, through a small root helper (`bb-netcut`) where the system needs one. A node that cannot cut the network installs anyway and says so (95bebe6, d987f70)
- A node tries a new agent before installing it, and goes back to the one it had by itself when the new one fails to load, crashes three times or cannot reach the controller for ten minutes; the bell says so, and that build is not sent again until you press Update agent (6e5a538)
- `sudo aerieos-agent root-asks off` at a machine's console switches off every root command the controller can send there, and the node's row says so (ff55bda)
- The Spaces page has a Compact view beside Full, which folds each card to its name (2883407)
- `aerie map show NAME` prints a definition whole, and `aerie design edit NAME` changes one design rule or page note in place (1cf46c9)
- Pack format 4: a Docker app declares its own fields (folders, ports, text, secrets, choices and switches), whether it runs on the machine's own network, and what replaces it when it is being retired (d41d0ea)
- An app that calls AI models picks a model router on its panel and gets a key of its own there; its spend shows under the container's name, and the key goes when the container does (a08dcee)
- Import anyway, on the Storage page and on a new stick's Restoring a saved configuration page, brings back a pool last used by another system, such as the machine's own pools after its stick died, once its name is typed (2d591be)
- Bugs and changelog lines are tied in the notebook, never in the file: a fixed bug records the commits that fixed it (`aerie bug fix B7 B8 --commit SHA`, `aerie bug fixed-in`), and its row and the changelog editor tie it to the line that says so, write one, or say why it needs none (`aerie changelog link`, `unlink`) (bd4bf07)
- A repository's Settings has a Releases section: whether a fixed bug with no changelog line holds a release or is only said, and what each of a release's files is for, shown as a table at the top of every release AerieOS makes or publishes (bd4bf07)

### Changed

- Upgrading: this release moves /config from state 21 to state 26, so once it has started on a /config, an earlier build no longer starts on that one (8a8f0b4, b49f127, ff55bda, 2883407, d41d0ea)
- New container from the Library draws the app's own panel: the fields it asks for (Immich its photos and its database folder, Nextcloud its files and admin account), who it runs as, the time zone and its port. The panel owns those values: the compose file is read-only, and Edit the definition by hand, asked first, leaves the app's panel for good (d41d0ea)
- A container made from an app remembers which app: its row's Configure reopens the app's panel with its values, and offers a newer version of the app when the Library has one. (d41d0ea)
- Home Assistant runs on the machine's own network and is no longer privileged (a USB radio still needs its device passed by hand). Sonarr, Radarr and Prowlarr are an app each; the combined arr stack is being retired, and one already made keeps running (d41d0ea)
- The Library names its two updates apart: Software update installs a newer program on a node, and Manifest update takes the catalog's newer pack definition, showing what it changes first; the Updates chip counts both (593a44d)
- A node's agent works in an account's folders as that account, no longer as root, and files a container left root-owned in a space go back to the space's owner (f2a45ad)
- Sessions on a node use AerieOS's own tmux settings rather than the account's `~/.tmux.conf`, a new worktree is filled by the session that enters it, and an account enters only the spaces it has a terminal on. Upgrading: a session started before the update may need its terminal opened once before Restart works (0f4f618)
- An update that cannot move /config forward puts it back as it was and starts the release you came from, leaving a note in /config/update-did-not-land.txt; it is not tried again until the note is removed. Snapshots kept for 0 days now means none, and keeps the snapshots a repository already has (8a8f0b4)
- Terminals, files and VM screens on a node cross your network encrypted, each node with its own certificate that the controller pins. Upgrading: each node takes it with its next agent update (0cfbf38)
- Deploy keys are sealed under the install key and opened only into the ssh agent. Upgrading: the keys you have are sealed at the first start (75b436e)
- The password hash Samba needs is kept only for people a share names. Upgrading: somebody newly named on a share signs in to AerieOS once before the share opens to them (b49f127)
- Passkey signatures are checked by the cryptography library; a controller without it seals nothing and says so (75b436e)
- Controller settings, Network, Connection has Reverse proxy in front, so failed sign-ins are counted per visitor and not against your proxy (b49f127)
- Release and `aerie version release` tag the commit pushed to the remote, not what is in the folder, and a stable release or a candidate is cut only from the branch builds come from (8736503)
- A release draft's row says what keeps it from being published, the bell says as soon as a release's CI run ends whether every file is there, the Android app is signed in the run that builds it, and `aerie version` on a pre-release tag says what the tag says (8736503, cadab82, 59da71e)
- Every release of AerieOS is built by one run that passes lint, the unit tests and every browser suite before anything is published (0d187b2, cadab82)
- The configuration's backup carries the install key, sealed under the backup password, so the password alone restores everything; copies made before are marked as without it (ff55bda)
- A node that pinned the release key runs root's tools from the bundle only when the release signed them (ff55bda)
- Pages no longer lose what you are doing when they refresh: text being typed (its cursor and an input method's composition too), a pick in a pulldown, an open section and an open dialog stay as they were, on every page and view (c60f33c, b73b098, 9a94691, a1204ba, 1782e35, 21fd9f6)
- The dashboard is faster and lighter: its status read costs about a quarter of what it did, the page is a third smaller to download, a page, view or terminal not on show stops refreshing, a long list builds only the rows it shows, and `aerie` commands start sooner (c32326f, 44323cb, 7e05263, 218ba7c)
- While the controller restarts, the page stays and says so, its buttons resting until it is back; after an update it says which version it runs now, with What changed (72394e2)
- Controller settings opens on a Controller section: the doctor's checks with their fixes, the free space, the database's size, the nodes online and the sessions open; the doctor's panel is a short list of what is wrong that opens it (6ed2274, a2bcdf0)
- More settings are tables edited a row at a time: a node's mounts, path mapping, CI runners, repositories and USB controllers, a space's Also reaches, Also works on and snapshots, and nginx's certificates; an Emulator system image installs from its own row, or several with Select several (f2e1cc1, dfa2dcb, 44f6a7f, 1d4f588, d3d5c70, 447e9fc)
- A node's Sessions section shows what keeps its sessions apart as four lines with a state each, and counts the sessions open in each space (e4c521c)
- File access over FTP to a space can be set up by anybody whose role gives File access Write there (0efa969)
- One look across the dashboard: one height for every button and field, a faint gradient on buttons, one hairline, the same type for every row's name and the line under it, one height for every row of tabs, a true yellow for warnings with the same green, yellow and red in every theme, see-through warning bands in the dark themes, pulldowns as wide as their longest answer, and the same chevron on every fold (201649c, 19856ba, 6710524, 58ea9c9, 48073c8, bea7ad0, 698ed89, 1912504, 1c5977a, fc16521, 4318716, 4fda6c4, 1b82535)
- The Nostromo theme dresses the rail, the search, the tiles, the cards and the dock (586f9f7)
- The Git view lists commits by day with the branch graph behind a switch, loads more as you scroll, and opens the diffs by itself only when three files or fewer changed (a549e40)
- An Artifacts file is one line with Download and its main action, the rest behind its ⋯; a press opens where it is and what built and signed it (484e390)
- The Design view's pages are rows, each at an address of its own, and its long lists load a page at a time (c85ba2e)
- A space's id, branch and notes read the same on its card, its notebook's header and Home; the header also says when a phone is lent to the space or its code is being mapped (042caa2)
- A node shows one state: online, not answering, draining or disabled (391cf7c)
- The header over Machines, Build and Containers is one row: the machine picker beside its state, which opens that machine's page (e9b80fb, 2e9ce87)
- Start agent and Manage agent open a dialog rather than a menu beside the button (89c7709)
- Favorites replace pins: a star marks a space, Home lists your favorites, and the Spaces page's Favorites chip narrows the list to them. Favorites and archiving are each person's own; a space archived before stays archived for everyone who had it. The Spaces page fades between Full and Compact (63adcc9, 2883407, 797308b)
- Dialogs behave one way: the main button first, the way out after it, anything that cannot be undone last; a press on the page around a dialog, Escape and Back each close it, and the focus goes back to what opened it; on a phone every dialog fills the screen, its buttons at the bottom (a6403f5, a9ab7bc, 8acd882, 1277b83)
- A space card's back has Settings at its top right and Back in its foot (797308b)
- A test named as a sentence counts as described on the Tests view (4b5c08b)
- A notebook view loads in the shape it lands in (a2e4bf4)
- Taking an old array over waits until every data disk the plan names is adopted, since the old parity it reformats is their only protection; a disk missing from the machine no longer stops the rest being adopted read-only (2d591be)
- Landing a move names the old controller's version when the bundle is too new for this install, checks the stick has room first, and says what it could not bring (the install key when it was not ticked, a space whose folder is not here); its confirmation says when the bundle was packed (2d591be)
- The held start's banner says what it holds: no session starts until you press Start, and what the machine already had comes up as before (2d591be)

### Fixed

- A wiki that cannot be read says why (9f8d3ef)
- Pressing the rail, a sub-page or a notebook view no longer shows a spinning ring that pushes the row aside (2cad430)
- Certificates from Let's Encrypt renew with the image-update checks turned off too, and a failed renewal is logged (71a209b)
- A controller restart no longer throws away unsaved work: with something unsaved, the page offers Reload rather than reloading (71a209b)
- A VM's screen in the dock is no longer left behind its dark cover (71a209b)
- Taking a retired node's folder off a shared toolchain store works (71a209b)
- A job on the controller that prints nothing still ends at its time limit, and what it started ends with it (71a209b)
- `aerie lint` in your own space no longer applies AerieOS's own house rules (71a209b)
- Wrong passwords through the home tunnel are counted per visitor, so one person no longer locks everyone out for fifteen minutes (b49f127)
- A session on a node enrolled by a public hostname reaches its controller, and its terminal opens (b49f127)
- A repository whose daily snapshots were switched off keeps them off (0 days kept) and keeps its snapshots (8a8f0b4)
- An audit entry or a job whose id was taken is kept under another, not lost (8a8f0b4)
- A hostname being typed on the nginx page is no longer wiped by a refresh (e688169)
- Ending a session just before a restart still ends it, and a coding agent's sign-in in progress survives the restart (ff55bda)
- Two calls at once can no longer both retire a node's token, and one handed out before a node was enrolled again can no longer come alive (ff55bda)
- A container's Agent pill shows a changed Run its container setting at once (eb4e0a5)
- A press that never reaches the controller says so, and an error the page meets is shown (2df776a)
- A button's spinning ring follows its own press alone (2df776a)
- A busy page (Jobs, Storage, VMs, Users, Schedules, Scanners) never draws an older answer over a newer one (2df776a)
- Less motion also stills a dialog opening and a page a press leaves (7f0448c)
- A section pressed open while it is closing stays open (7d1e7e7, 488e06f)
- A page opened from a space's page (nginx, Scanners, a Library entry) opens again, its Back naming the space (56e74af)
- A managed container's Edit dialog stays read-only through a reload (8afcb16)
- New container from the Library suggests a data folder named for the app picked (b1b7816)
- A pack installed from an earlier manifest says so, with Install again (4214389)
- `aerie devapp rebuild` no longer says an instance is up when its container stops at once (4d77c2c)
- One file a node cannot sync no longer holds back every other change; it shows as the space's sync error (501a681)
- `aerie git push` on a node fails when a commit made there has not reached the controller, where it pushed the older tree (5d08d15)
- The changelog editor shows what Save kept (6cab345)
- A node with a synced copy catches up in moments after git packs its objects, where aerie waited on it for minutes (5412515)
- Six dialogs that had their buttons at the left have them at the right, clear of notices (4dd850e)
- A VM keeps its console password through a hardware change, a start and a move to the LAN bridge (3df960a)
- A space's settings name each other branch of its repository, where they said "1 repositories" (b5a5d69)
- A session held while AerieOS is down can read and save its memory (59bcfa3)
- `aerie map` names an arrow function in a conditional rightly (1cf46c9)
- A tool pack's Manifest update keeps the catalog's newer pin (c3da2f9)
- Minimize on the Sessions page takes away a tab that was opened again (562e2fb)
- A notebook's Roadmap and Bugs history shows its title again, and on a phone its time window sits beside the search (070a1f9)
- A conversation with nothing in it opens as a small dialog (070a1f9)
- A toolchain shows it is updating as soon as Software update is pressed (bbe559b)
- A second container from the same Library app gets a name, folders and ports of its own; it was given the first one's (6f8491c)
- Moving a controller: a node that checked in after the bundle was packed follows the move (it held a key the new home had never seen), a node on your network keeps the address it knocked at rather than being sent to the tunnel's name, hosting-only and locked-down nodes follow too, and the line a node runs by hand names an address (2d591be)
- A move lands on a home that keeps deploy keys, a stick among them, where it stopped and put everything back; a landing no longer starts a second dashboard on the half-moved state; and a moved controller still offers Download the bundle (2d591be)
- A move or a configuration backup no longer carries the controller's earlier backups and pre-update copies: a state of tens of megabytes made a bundle of gigabytes (2d591be)
- After a stick dies: the configuration's copies now reach the machine's pools, where a new stick finds them, and a restored configuration takes back its system pool with its containers, VMs and spaces rather than setting them aside (2d591be)
- Moving off another NAS: a disabled or missing disk on the old array is shown, and nothing writes to the array until it is rebuilt there; a two-disk pool is adopted as one pool; the stick's fixed address survives the network bridge; the first run never offers the old system's disks to erase; the people and their share passwords are kept when the stick names no owner; and a reset before the first start no longer loses the prepared configuration (2d591be)
- Both stick makers refuse a stick too small for the image before erasing it (2d591be)
- AerieOS USB Maker writes the newest dev build while no stable release exists, and says where to pick the dev channel for its updates; its default stopped with no way back (2d591be)

### Security

- A coding agent's session reaches only what its own verbs need: it could read the list of accounts, its person's chat and layout and the controller's settings, and type into or end its person's other sessions; and its token opens none of the dashboard. Upgrading: a session that photographed the controller's dashboard photographs a dev instance of it instead (`aerie devapp`) (2241625)
- A node's recorded address is where its calls come from; a forwarded header counts only from a proxy this install trusts (f578e79)
- An OS update takes only an image built by AerieOS's release workflow on a version tag (14a575e)
- A CI runner on a node can no longer be used to take root there (d9f36a9)
- Removing a phone or clearing its snapshot can no longer delete files outside its owner's folder (2ff2d4e)
- A VM's shared folder is checked at every start, and the guest can no longer make setuid programs or device files on the host through it (398fe52, 460dd69)
- A VM can no longer join a container network's bridge, and an ISO added under a name already there is checked against its SHA-256 (3df960a)
- Shares from other machines, the array's disks and adopted disks no longer honor setuid programs or device files (3e758c5)
- A share can no longer be named global, homes or printers, and FTP never runs as root (1013735)
- A coding session can no longer reach another account's sign-in through links in its own cache folder, nor the host's per-user runtime folder (9c8f0c4)
- An old system's VMs are adopted with only what they need to run: extra QEMU settings, dnsmasq options and folders or ISOs outside the adopted disks are left out and listed, and a VM whose disk or firmware lies elsewhere is not defined, with the reason (afd45dd)
- A coding session's changes to the shared Flutter install stay in that session, where they changed Flutter for other spaces and CI jobs (5601c65)

## 0.9.0-dev.5341: 2026-11-12

### Added

- Gemini, Google's Antigravity CLI, can be added as a coding agent from the Library: a pack in the vetted catalog brings it, handed the briefing and held by the same guards as the agents AerieOS ships. It signs in with a Google account in its own session's terminal (347605e)
- Gemini is signed in from its page: open its row on the Installed page with the node picked and press Sign in, and the page shows Google's link and a field for the code, which works on a phone. Any coding agent a pack brings is signed in this way where its pack says how its sign-in goes; its sign-in is sealed on a node that seals sign-ins, and Sign out removes it (732cb3c)
- A conversation can be given a label and a note, and be kept: Edit on its row of a space's Sessions view names it, notes it, and keeps a copy on the controller that outlives its agent's own cleanup; aerie transcripts label, note, keep and unkeep say the same from a session (b64cf66)
- A terminal has a hot bar: Esc, Shift+Tab or Tab, the arrows, Enter, Ctrl+C and page up and down a press each, and Links, which lists the links the terminal shows to open or copy, so a sign-in link a program prints can be opened on a phone. At a desk it floats over the terminal's bottom right corner and folds to a handle; on a phone it is the band at the terminal's foot, a line of keys that scrolls as the dock's tabs do, in place of the Keys panel, whose keys are on the line (467cb8e)
- A coding agent a pack brings can say where who is signed in is read (signin.flow.who: the keys to follow in the file its sign-in is kept in, or another file beside it) and sign out by taking keys out of its settings file where the program has no sign-out of its own (signin.flow.forget); both are catalog framework 2.2. The agents AerieOS ships are described this way too, in their official packs, so a pack's agent can do at its sign-in whatever a shipped one does (300436f)
- Help has Submitting to the catalog: one guide from writing a tool pack, a coding agent or a Docker app to a merged entry in the vetted catalog, with a worked example of each, how to try it on your own install, how to run the catalog's check, and what the maintainers vet. The Library's Add your own links to it (6c97ba7)
- A pack you added yourself can offer the coding agent it brings, on your own install: turn on Offer coding agents from packs added here in Controller settings, under Vetted catalog. For trying an agent of your own before submitting it to the catalog; off as it starts (8000f77)

### Changed

- A pack kept from the catalog has no Edit on its row of the Installed page either, as on its Library card (f46b202)
- Start agent's menu offers your conversations on a space as one pulldown with one Resume, each named by its label or its first words, where it listed a row and a button for each; a link under it opens all of them in the Sessions view, which has a find field past five (b64cf66)
- A Library card names who its tool is by (Google, Eclipse Adoptium, Anthropic) to the left of its pill, and the pill reads Packaged by Aerie where it read Built by Aerie: the pill says who packaged a tool, never who made it. A toolchain that puts several makers' tools together is by AerieOS, with each credited on its Details page (53fddea)
- A sign-in job's log holds the link and the one-time code for every agent, each on a line of its own, and never the program's own screen, as a pack agent's did already; Claude's link is read from a terminal wide enough to hold it on one row. Upgrading: a node signs in this way from its next bundle, within ten minutes of the controller's update; a sign-in started before then is read as before (300436f)
- The Files page is laid out as a file explorer: a node's places down the left with Trash last, one bar with where you are, a filter, New folder and Upload, and a plain listing with icons, sizes and short dates; on a phone a row is one line. Trash lists what was deleted by its own name and when, and Put back returns it to where it was (66c8e3d)
- The Library no longer lists a catalog entry this AerieOS cannot take, one written in a newer pack format or for other release lines; its head counts them under Not for this AerieOS. A pack you already hold that stops fitting after an upgrade is switched off, not removed: no session gets it and its agent is not offered until a version that names this AerieOS is kept, which its card offers. Upgrading: nothing to do; a pack that names no release lines is unaffected (8000f77)

### Deprecated

- The page's routes for pinned and custom commands (/api/pin for a command, the custom command edit) and their two files in /config are no longer used by the page and go in a later release; /api/send stays (5bcf1d8)

### Removed

- The Commands panel under a terminal is gone: the press at the end of a phone's hot bar, the band under a desk's shell, the lists of pinned, own, Linux and git commands, and the dialog for a command of your own. A shell is typed into, and the hot bar keeps its keys and Links. Upgrading: commands you saved are no longer reached from the page; they stay in /config/custom-commands.json until the release after this one, so copy out any you want to keep (5bcf1d8)

### Fixed

- Sign in on Claude Code's row opened a link cut off at its first line, so Claude's page said only that the sign-in did not complete: a newer Claude Code prints the link wrapped and as a terminal hyperlink. The whole link is read now, for every agent's sign-in (54f906a)
- A kept pack that brings no aerie verbs says nothing of verbs in its dialog; it said 'Verbs: .' (92ae1e4)
- Check for updates on the Library reads the vetted catalog again, so a newer pin of a kept pack is offered at once; it showed up to an hour late (70aa16c)
- The message bar under a session's terminal, for an account with no shell, names the agent the session is; under a Gemini or a ChatGPT session it said Claude (d416735)
- A thing's page that came back after a reload without what it was for opens the Installed page; it read 'Installed is not installed on NODE now'. A Library entry's page does the same with the Library (f68f872)
- A release deleted on the git host leaves the bell; its row stayed as a release missing its files and was asked after again and again (b0a8553)
- A card's line about where a space's sessions run names the space as it is shown everywhere else; after a move it used the folder's name (a218047)
- A session or a shell that ends before it starts shows why: the reason was pushed off the top of a terminal shorter than 24 rows, which left only the line saying it had ended. Upgrading: a node shows it once it has this build's bundle and session helper, which it takes by itself (f69d77b)

### Security

- A sign-in job's entry on the Jobs page and in /api/v1/jobs no longer carries the session token minted for its flow, which every reader of the list was handed for the half hour it was good. Upgrading: nothing to do; a token handed out before the update ran out within thirty minutes of its sign-in (ac4b721)
- An account with two-factor sign-in is no longer let in over FTP on its password alone: it gives its password with its authenticator app's six-digit code right after it, as one word, and its password alone is refused with that sentence. Upgrading: an FTP client that kept such an account's password has to be given the code each time; an account whose only second factor is a passkey adds an authenticator app under Profile to use FTP (37a765d)

## 0.9.0-dev.5284: 2026-11-12

### Changed

- A pack kept from the catalog has no Edit on its Library card. Edit is for a pack or an app you added yourself; a catalog pack's kept copy is reached from its Details page, on the line that says where it came from (82a452a)
- A pack that brings a coding agent is listed with the coding agents on the Installed page, where it was listed among the tool packs, and its page says where it signs in (82a452a)

### Fixed

- A session that cannot start on a node because part of its view could not be mounted says which part; it said only 'No such file or directory' (6ee24d7)
- A session or a shell starts again on a node set up before AerieOS had its name, once that node's agent has restarted: none did where the node carries a CI runner's folder, ending at 'this node could not build its view' (55a9cd1)
- A session's view leaves out the agent's own folder on a node set up since AerieOS had its name, or whose Enroll script was run again: it was left in view there, readable as far as its files' permissions allowed (other spaces' build caches and containers' data among them) (55a9cd1)
- A pack installed from the catalog says where it came from on its page and its Library entry; it said 'Made here' (15b6a4f)
- A command a house rule refuses is refused in a Codex, Copilot, Grok or OpenCode session too, and a check that fails at the end of a turn sends that agent back to work once: both held Claude Code's sessions only, and in the others the command ran and the turn ended. Upgrading: a session of one of those agents started before the update keeps its old hooks; restart it to have it held (0b24dab)
- A session on a node is not asked about the aerie commands AerieOS itself decides: the rules that say so reached only sessions on the controller's own machine (5a603f4)

## 0.9.0-dev.5269: 2026-11-12

### Added

- A pack can bring a coding agent with a hook protocol of its own, described in its manifest: how its hooks file is laid out, where its payload keeps each thing and how each answer is written. The next such agent needs no update of AerieOS, and where its hooks file is also yours, its guards sit beside your own hooks (14b6057)
- A built-in toolchain's recipe can be put right from the catalog: when the signed catalog holds a newer one (a download address or a package list that moved upstream), the controller and its nodes use it without waiting for a release of AerieOS (2f16bb0)

### Changed

- Moving a controller from or onto a machine of its own (an AerieOS stick or disk, or a bare-metal install) carries its secrets files and ssh keys, where you were told to copy them by hand as root. Anything in them that is not a plain secret is left out and named (202a994)
- A file in the secrets folder is read as plain NAME=value lines and never run. Upgrading: a line there that is not a plain value (one with $( ), backticks, a $VARIABLE in double quotes, or a command of its own) is no longer honored and the controller's log names it: write the value out in full, in single quotes. A line that sets PATH or the like is left out too; it used to stop the controller starting (4789074)
- A catalog entry written in a newer pack format than this AerieOS reads says so on its Library card (Needs AerieOS X or newer) and is not fetched; it used to be refused only when you pressed Install. The format now has a number that only grows, so a pack that works today keeps working (f44c779)
- The Library says who stands behind each card as Built by Aerie, Verified or Vetted, where it said official or vetted: Built by Aerie is what AerieOS ships or its maintainers wrote, Verified a verified vendor's own pack, Vetted anybody's pack the maintainers reviewed (dee246b)

### Fixed

- A display adapter that is not an AMD card is no longer listed as an AMD GPU a container can be given: every adapter was, a VM's and an NVIDIA or Intel card among them (e51c4c0)
- First run marks a disk SMART calls failing; no disk could be marked before (e51c4c0)
- A machine just started no longer says it has no internet for up to ten minutes after its network comes up (e51c4c0)
- The UPS feature installs on AerieOS's own image, which now carries what it needs (e51c4c0)
- A move or a backup that carries the install key lands on an AerieOS stick: it was refused with 'Permission denied' at the key once the system pool had been placed, which Moving here does just before (3e4f7df)
- On Moving here, a bundle you picked is still picked when you press Land it here; the page could drop it and ask for it again (7980d72)
- A catalog pack kept in a folder of a larger repository installs on a node; the install ended at 'bad object' before any of the pack's own steps ran (2ea3823)
- A catalog pack that brings a coding agent sits with the coding agents on the Library before it is installed, where it sat among the tool packs (433e4d2)
- The Scanners page no longer names a section [object Object] while it loads (3d3efc2)

## 0.9.0-dev.5236: 2026-11-11

### Changed

- This release names a spare for the catalog's key and for the release key. Upgrading: a node pins the spare when its Enroll script is run on it again; until then its row says no spare key is pinned, and it goes on taking updates signed by the first key (ff87870)

### Fixed

- On a phone a space's header keeps its buttons on the name's row: with a longer name, several repositories and Manage agent, the menu's button dropped to a line of its own (125d3e7)

## 0.9.0-dev.5230: 2026-11-11

### Added

- Each signing key can have a spare, so a key that is lost or has to be replaced no longer cuts installs off: a release may name a second key for the catalog and for agent updates, an install reads a catalog signed by either, and a node takes an agent update signed by either. Upgrading: a node enrolled before a spare is named pins it when its Enroll script is run again, and its row says so under Updates until then (23c0207)

### Changed

- The catalog is signed by a new key, which this release carries. Upgrading: an install on 0.9.0-dev.5221 or earlier keeps the catalog it last read and refuses newer ones (its Library says the index's signature does not match) until it is updated to this release; nothing installed is affected (2713dd2)

## 0.9.0-dev.5221: 2026-11-11

### Changed

- How each coding agent is installed is now a recipe in its catalog pack, so when a vendor changes its installer (as OpenCode's did) the fix reaches every install through the catalog with no new release of AerieOS; an update's first line says when the catalog's recipe is the one used. Takes effect on a node once its agent has updated (24f3a37)

### Fixed

- Updating OpenCode works again: it failed with 'installed, but no opencode to run' since OpenCode's installer moved where it puts the program. Takes effect once a node's agent has updated (fb6049b)
- An agent's update, sign-in and sign-out jobs say what they are on the Jobs page and in aerie jobs, where OpenCode's (and in aerie jobs every agent's) read 'exec' (fb6049b)

## 0.9.0-dev.5214: 2026-11-11

### Changed

- A coding agent no longer second-guesses the aerie commands AerieOS itself decides: a release, a push or a roadmap change that the space's Agents may allows is not refused or asked about again by the agent's own permission check, which could differ from one day to the next. Claude Code, Codex, Copilot and Grok are each told in their own way, and a pack's agent can say how in its manifest (agent.allow). A session picks this up when it starts, so restart running sessions after the update (d0297ee)

## 0.9.0-dev.5211: 2026-11-11

### Added

- aerie diag has a tunnel section: whether the home tunnel is running and registered, whether its name reaches this controller, and its last lines; a secret that is set says so in the settings section, where it printed as empty (03d106d)

### Changed

- Only one controller can run on a configuration folder at a time: a second one started on the same /config stops with the reason, rather than writing over the first (e303494)
- A backup and a move's bundle copy the configuration at one moment, rather than file by file while it is being written; the copies kept before an upgrade no longer carry the install key (e303494)
- With Run its container on auto, a session's build still runs at once, unless its compose file asks for more than its own folder (the host's files, privileges, the Docker socket): then you are asked once, with the list, and your Allow covers that file from then on (0c4735d)
- A node locked out because a token it had replaced came back now says it may be a machine restored from a snapshot or a backup, and that Enroll script on its row brings it back (ac7e5dc)
- A node keeps its files in /etc/aerieos and /var/lib/aerieos and runs the service aerieos-agent, under AerieOS's own name. A node from before changes over when its Enroll script is run on it: the folders are renamed with the old names left as links, and builderbot-agent still works as a command. Until then it runs as it did, and both names answer (c850175)
- A page already loaded once in a browser opens without asking the controller about each of its scripts again: a repeat load was 82 requests and is one (8add20a)
- An open page no longer reads the whole status every two seconds while a coding session is working: the turning mark in a working session's title is no longer taken for a change (b53ac75)
- A coding session's tool calls no longer wait about two seconds in every twenty while their gate asked the controller for its whole status, and every aerie command starts about 50 ms sooner (873e79e)
- A command that acts on a space's tree right after an edit there (aerie git push after a commit, aerie version) no longer waits up to half a minute for the node's own change to come back to it. Takes effect on a node once its agent has updated (fe36377)
- The Jobs page and Home read a short form of each job rather than the script or configuration it carried: a hundred jobs were over a megabyte, read again whenever any job moved (89a91dd)

### Removed

- The ISO is no longer an installer: its boot menu offers no Install, and a new machine is set up from the USB edition (the stick's image also serves as a VM's disk). The ISO stays on each release as the file a running AerieOS machine updates from. An installer on the machine's own screen is being built. The ISOs up to 0.9.0-dev.5173 could not install on a blank machine in any case (f725a42)

### Fixed

- Installs and space clones that were queued behind another job when the controller restarted are picked up again, or named on the Spaces page as not started, rather than dropped without a word (e303494)
- aerie changelog missing, and a release's own check for bugs owed a Fixed line, no longer run past three minutes and end with nothing said on a space with hundreds of fixed bugs (879e7c2)
- The Enroll script's last lines say the machine's address again, where they printed 'my_ip: command not found' (874b4d1)
- Home's updates due counts updates only: a failing disk, a hot one or a restart owed is no longer one (874b4d1)

### Security

- A node is handed a session's credential only for a space that works on that node and a person who may work on that space. Before, a node that merely named another space's session was handed its credential, so one node taken over reached every space (e9502c6)
- An accounts file that cannot be read no longer opens the make-the-first-account page to whoever reaches the dashboard: nobody signs in until it is mended or put back from a backup, and nothing is written over it. State files are now synced to disk as they are written, so a power cut does not leave one cut short (e303494)
- A coding agent's session can no longer change its person's Profile: where their notifications go, their browser sign-ins, their second factor (e9502c6)
- A CI runner registered to a public repository says on its row that a pull request from anybody can run on that node, and which setting on the git host to change (61a3651)
- A container's compose file is checked for more ways of reaching the host before it is built: the host's other namespaces, another container's volumes, a volume bound to a host folder under another name, a build that uses the host's network or ssh agent, and a folder that is a link to the system (35f094d)
- A node can pin AerieOS's release key and then takes only agent updates the release signed, whatever its controller sends. Nothing changes until a release names the key; a node's row says which it is under Updates (ac7e5dc)

## 0.9.0-dev.5173: 2026-11-10

### Changed

- A job pressed while another is running is queued behind it rather than refused, on the Library, the Installed page, a container's row, a node's system changes, Reboot and Shut down, and a new space's clone; the card or row says it is queued, and pressing the same thing again does not queue it twice. What still cannot happen during a job, such as renaming a container or disabling a node with sessions on it, is ghosted with the reason on its row (3d75e07)
- Two people can sign in to a coding agent at the same time, and a sign-in left open no longer holds up a build on that node, nor waits behind one (b757ee1)
- Restart on a session, the tests panel's output, and a container's shell right after an update now wait until they can go through, rather than asking you to press again in a moment (b757ee1)

### Fixed

- A node that reached a move's new home and then came back to the old controller is taken back by itself, rather than refused every five minutes until it is enrolled again (5640b84)
- The bell and the doctor's buttons no longer show a loading ring under their icon when pressed, and any other icon-only button that is still waiting shows its ring in place of the icon (ae30aba)
- A certificate through Cloudflare's DNS waits until the record can be seen before asking Let's Encrypt, and says so when it never appears, rather than waiting a fixed time and failing with Let's Encrypt's words (b757ee1)
- A node enrolled at the public hostname of Reach from outside follows a move to a controller on the local network: it is told that hostname rather than the new home's local address, and Prepare to move no longer warns about it (6dd5554)
- A machine's first boot no longer fails to make the machine its own node when its dashboard answers the agent's download with an error in its first moments: the download is tried again (101fb59)
- The bell no longer loses its whole list while a node is being turned away or has shown a retired token (7e481f5)
- A node no longer restarts its CI runner in the middle of a job when the runner has updated itself, which canceled the run (d047877)
- The Analysis page shows its findings once they arrive, rather than loading until something else on the page moved, and its filters redraw it (273b47b)
- On a phone the Files page's filter shares a line with New folder and Upload rather than spanning the page above them (ea6e923)
- After a controller update its nodes are back within seconds, rather than showing quiet for a minute or two while their agents waited to ask again (ed35650)

## 0.9.0-dev.5146: 2026-11-10

### Added

- Prepare to move names any node that dials in from outside the local network when the new home's address is a local one it cannot reach (133a1ba)
- New container's Compose pane has Import a compose file, which fills it from a file on your computer and names the container after the file (16a8572)

### Changed

- The move token given on the first page is not asked for again when the move lands, and where the old controller ran on the same machine the landing asks for the bundle alone (133a1ba)
- The old system's containers and VMs are brought back from the machine's Containers page, and are found where they usually are when the stick was made without the old system's backup (133a1ba)
- New container offers a ready app only when the Library's New container opened it on that app; apps are picked on the Library (133a1ba)
- The old system's containers come back as compose files: Download compose files saves a zip of them, each with the image, settings, ports and paths it ran with and what it will not do as written said at its top, to import with New container; Make the network makes a network the old Docker kept for its own containers as a bridge of its own (16a8572)

### Removed

- Make and start for the old system's containers. Upgrading: once this machine's agent is updated, press Read again on its Containers page, under Containers and VMs from the old system, then download their compose files and import each one (16a8572)

### Fixed

- Moving here's pool and folder picks and its After it lands step no longer squeeze long sentences into a grid, and each pick's button sits beside its field (133a1ba)
- A move from a container install onto a machine no longer risks retiring one of its nodes and moving that node's spaces onto the new machine (133a1ba)
- The old system's VMs on this machine's page say each defined VM's name once with its buttons beside it, Define the VMs sits under the VMs it defines rather than under another's buttons, and whether one starts with the machine is a tick (f4e0613)

## 0.9.0-dev.5138: 2026-11-09

### Added

- A controller's own machine now runs containers: the Containers page, the Library's apps and Make and start under Containers and VMs from the old system all work there. A session's build on that machine waits for a person, and a container there has no Shell (0da04aa)

### Changed

- Moving a controller here asks only for its move token on the first page, not for an account the move then replaces (4cc9d2c)
- A controller's own machine is now a node like any other: it is on the Nodes page and in the picker of the Library, Installed, the Emulator, the Phone and the CI runner, so toolchains and coding agents install on it; its name, disks, console password, restart and shut down moved to its row on the Nodes page, and the Controller group's page, now This controller, keeps its release, updates and older versions (4cc9d2c)
- The first-run page has Generate console login and Shut down at its top, in place of a step asking for a console password (4cc9d2c)

### Fixed

- On a stick the data partition now grows to fill the stick at boot, as it was meant to; it had stayed at 2 GB on a stick of any size, which filled up and left no room for an update (c783e0f)
- An OS update no longer loses the machine's ZFS pools at its first boot, which took the spaces, the sign-ins and the secrets with them (e914d08)

## 0.9.0-dev.5128: 2026-11-08

### Added

- While a machine is first set up, its screen or a KVM logs in as admin with no password, even if the dashboard or the agent has stopped, and the first-run page offers a password to keep a way in after setup ends (cf50004)

## 0.9.0-dev.5123: 2026-11-08

### Added

- The bell says when an adopted array is writable with no parity yet, with This machine on the row, and when a stick's own partition is running out of room; This machine shows that partition's room (80b84fe)

### Changed

- Taking the array over no longer holds the machine for the hours the first parity sync takes: the job ends once the parity disk is ready and the sync runs in the background, as Sync now and Scrub do too, its progress on This machine and the Storage page; the first-run walk no longer offers the takeover, which comes after it from This machine (80b84fe)
- A bar shows how far a sync, scrub or parity check is, and how much of a bundle has been sent when a move lands; a first-run step held behind a job says the job's step and how long it has run (80b84fe)

### Fixed

- On a stick, SnapRAID's content file (a catalogue of every block of the array, gigabytes for a large one, rewritten whole as a sync goes) no longer goes on the stick's own partition, which it filled during a first sync, taking the controller down with it; it lives on the data disks (80b84fe)

## 0.9.0-dev.5119: 2026-11-08

### Changed

- A new Unraid or compose install keeps its state in /mnt/user/appdata/Aerie-Workshop, and the template's hostname is aerie-workshop; an install already running keeps its own folders. Upgrading: a compose install that never set APPDATA_PATH must set APPDATA_PATH=/mnt/user/appdata/BuilderBot in its .env before it updates, or it starts on an empty folder (9c94749)
- Every button that starts something shows it was taken: one still working after a moment wears a spinner, and Download the bundle says Packing until the file is ready, a failure said on the page rather than as a page of its own (56f8685)
- The first-run walk takes its steps in order: a step that needs the one before waits, saying which, and while the machine runs a job (adopting the disks, moving to a pool) the steps that would start another wait for it, the page saying what runs, where a press used to fail with 'one at a time' (56f8685)

### Deprecated

- BUILDERBOT_TAG and BUILDERBOT_PULL in a compose .env are now AERIE_TAG and AERIE_PULL; the old names are read until 0.10 (9c94749)

## 0.9.0-dev.5114: 2026-11-08

### Added

- A stick offered a pool that holds another AerieOS install's folder now offers to set that folder aside (renamed to aerieos-system.old, then .old-2 and on, untouched) and use the pool, where it only refused; the picker says so before you press (ee21eac)
- A Files page under Machines: browse, preview, upload, download, rename, move and delete files on a node's pools, array, shares and mounted disks, for administrators, every change in the audit log; a delete goes to that disk's .aerieos-trash folder. A node's agent serves it once updated (8458483)

### Fixed

- Downloading a move's bundle needs only the bundle's own size free on the old controller's disk, where it needed up to three times that and could end in a bare "No space left on device"; a full disk is now said with what to do (95cc75d)
- A stick that goes back to the configuration from before an update keeps its logs in memory as before, instead of writing them to the stick (510d31c)

## 0.9.0-dev.5096: 2026-11-07

### Changed

- On a stick, the secrets folder with the install key moves to the system pool along with docker, the VMs, the toolchains and the spaces, so the stick alone opens nothing the controller sealed; a stick whose pool was picked before carries them over at its next boot (ee7e020, 5fb699a)
- Pages open faster: the status read every page waits on takes about a third of the time it did (the newest conversations and the roles are no longer read again on every poll), Controller settings measures what a move would carry side by side, the Library reads once when it opens, and a pointer resting on Containers or Build reads ahead what that page shows first (5897793, 31e5ea6, 2b03cbc, dee915b)
- Profile waits with every section it always has, and a person's roles on the Users page wait in their places, so nothing grows in after the page has drawn (e3d8adb)
- On a phone, a space's Docker view keeps its view toggle and buttons on one line and its status under them, where the status was squeezed between them (bf59b20, e610c71)

### Fixed

- A controller whose secrets folder is root's alone (every install on a machine of its own, a stick included, and a container whose secrets folder is closed as the install guide says) could not reach the install key it made there, so it sealed nothing and a move carrying the old controller's key stopped at landing with permission denied; the boot now says so if the controller's account cannot read its key (ee7e020, f957998)
- A move landing on a stick keeps the accounts the stick made from the old system's share users, with their SMB passwords, so shares already served to them keep their people; a name the moved controller already has is its account, and the landing says so (275cfe6)
- A landing whose spaces cannot be copied says so with what it set aside, instead of stopping with those lines lost; secrets the new home cannot write no longer stop a landing, which lands the rest and says to copy them by hand (2b4bef3)
- A bundle's secrets piece says when the secrets folder is root's alone and the bundle carries none of it, instead of packing it as empty without a word (1114a0b)
- A session's commit after a command the controller ran for it (a release's changelog section, a pull) no longer carries the old files back over what the controller committed (e9c1fef)
- A release keeps a changelog line's commit when the line was committed on its own right after its change (4108ed5)
- aerie settings names the hosting-only nodes ticked under Also works on (2daf041)
- The dock's tab on show, pressed, puts the dock down on the first press, also after a click in the page above (42d145c)
- An OS update takes the configuration's copy before anything else and stops when it cannot; a slot whose write was cut short reads as empty rather than as its old version, which the next update would have kept in place of the good copy; and the older slot picked by hand from the boot menu takes back its own configuration when a newer build wrote the one there, where its controller sat refusing to start (7c9c50c)
- A new OS image's boot menu goes on only once the health check marks its slot good, so a release with a broken menu cannot take away the way back to the slot before (6659f2a)
- Visiting an older version is refused while an update is on trial, which the visit would have spent a boot of or ended (84e5f03)

### Security

- A move or backup bundle's outer details (its kind, origin and versions) are held to its sealed body, and a bundle changed after it was made is refused before anything changes; bundles made before still land (679ccaf)
- The audit's digest of a change's parameters is keyed by the install's own key, so a short secret in a request cannot be guessed from the audit (808926d)
- A session's aerie nodes reads its space's own nodes, as the Nodes page narrows them; an owner's or an administrator's seat reads every node (6c75b33)

### Upgrading

- A controller that could not reach its install key (under Fixed) seals what it kept open at its first start on this release; nothing is asked of you (ee7e020)

## 0.9.0-dev.5065: 2026-11-07

### Changed

- A row on the Installed page that says an update is available has its Update button there, as the Library's card does (760de66)

### Fixed

- The mover moves nothing to or from a pool or the data disks that is not mounted, never overwrites a copy already on the other side, never follows a linked share folder and leaves a file a program holds open; a sync, scrub or check is refused while any disk of the array is not mounted, and the merged share tree is mounted only over disks that are (3c90807)
- A move lands one at a time, and a landing cut midway lands again from Controller settings; the database in a bundle is a whole copy however busy the controller is while it is made (2a693f3)
- A node whose controller came back from an older backup is taken back by any of its last month's credentials, not only its newest 200 (2a693f3)
- aerie version release run from a session no longer stops after three minutes with nothing printed, leaving the release half made (1653df6)

### Security

- Taking an adopted array over finds the old parity disk by its serial before giving it a filesystem: a reboot or a stick plugged in that moved the disks' names could have put another disk under it, and the takeover now asks for the confirmation on the machine itself and checks every data disk is mounted first (3c90807)
- Let it go no longer runs a spaces folder's give-back script from inside the folder as root, and a system pool is never a folder in memory (047ccd5)
- A move or backup bundle carries the install key only when its box is ticked, also on an install that keeps the key beside its configuration (2a693f3)
- A change made with the browser's sign-in is taken only from the dashboard's own page, never from another app on the same domain; wrong passwords are counted at every way in (the sign-in page, the command line, the app, file access): one address is held after 100 in a quarter of an hour (2a693f3)

### Upgrading

- A disk array adopted before this release is released and adopted again (Read only) before Take the array over, which now finds its parity disk by the serial the adoption keeps (3c90807)

## 0.9.0-dev.5053: 2026-11-07

### Fixed

- A controller moves onto a new AerieOS stick whose old system had share users; the landing was refused as the stick having other accounts (3a1d38e)

## 0.9.0-dev.5049: 2026-11-06

### Changed

- Each of a space's settings is changed in one place: what every repository shares (people, what sessions reach, toolchains, coding agents, its nodes) on the space's own settings, shown read-only on a repository's with a button to them; a repository may still keep its containers off some of the space's hosting nodes, pick its own test node, and set any Agents may dial apart, and the space's settings name each repository that does (64b2b7d)
- Fewer controls: where a repository's tests run is one choice under Build and test; the daily snapshot switch is gone (0 days kept takes none); terminal colors are Profile's for every space; Move the version is set on the Permissions view; Its VMs may hold shows only where VMs may be made (64b2b7d)
- On a phone a space's Manage agent, Shell and its menu sit on the name's row, and a notebook's view tabs stay pinned at the top as its page scrolls (f862844)
- Good, warning and error colors are the same in every theme, one shade for dark themes and one for light; the warning is a warmer amber (f862844)

### Fixed

- A space's session can rebuild a container one of its repositories has on a hosting node the space or the repository uses, however it got there; one made there before the repository joined the space was still refused (8bb4415)

### Upgrading

- Terminal colors set for one space are dropped: set them on Profile, under Your terminal, for every space. A repository whose daily snapshots were switched off keeps 0 days of them. (2aca16a)

## 0.9.0-dev.5037: 2026-11-06

### Added

- A controller restored from a backup takes back every node still there by itself, even one whose credential changed since the copy was made; a node that is gone simply never comes back (3a99086)
- Backup copies can also go to a disk or share under Other disks and shares, so a copy of the controller is off the machine; the section says plainly that it holds the controller, not the files on your pools (3a99086)

### Fixed

- A space's session can rebuild a container that one of the space's repositories sent to a hosting node; it was refused as left behind on another node (f24c5b1)

## 0.9.0-dev.5030: 2026-11-06

### Added

- A VM can have a TPM 2.0, ticked in New VM or its Hardware dialog, so Windows 11 installs; VM host now installs swtpm for it (fb8b5c7)
- Check parity on the Storage page's array reads every block back against the parity, says how far it has got, and corrects what differs only when you ask; its result lands on the bell, and it can run monthly (b4a2f62)
- A VM AerieOS did not make, such as one made in virt-manager, can be cloned into a space from the VMs page: its disks are copied and the original is left as it was (b88ad6f)
- A ZFS pool made on another machine, such as a TrueNAS box, can be imported from the Storage page as it is, and comes back after every restart until it is exported (d9db7ae)
- Download a backup under Move this controller keeps a copy of the controller, its spaces and their repositories under a token of its own, without arming a move: record the token, since it is shown once; the file and token never expire, and land on a new controller's first setup the way a move does (0ab205e)

### Changed

- A share's name and its folder may have spaces between words, such as TV Shows (8f2aa14)
- Moving a controller in is part of a new controller's first setup only: once its setup is finished, Move a controller here is gone from Controller settings and a landing is refused, so a controller in use is never replaced or merged into (0b40d0d)
- A reinstall never takes the data an earlier AerieOS left on a pool (its containers, VMs, spaces and the accounts' sign-ins): naming that pool as the system pool is refused, and a move token from the old controller is the way to bring it over (424c90f)

### Fixed

- Turning the IOMMU on under This machine's Features, or in the installer, works on an AerieOS machine; it stopped saying no bootloader was found (b656a35)
- An array made after another was destroyed syncs; its first sync stopped saying too many disks had changed (e5deabf)
- A node whose agent is turned away because the controller has no record of its credential, as after restoring the controller's settings from a backup older than the node's last check-in, says so on the Nodes page with Enroll again as the way back, where it said only that the agent had not dialed in lately (837ac48)
- aerie tidy ends the test servers a test run left behind when it was stopped early; it said nothing was running and left them for hours (2335ff2)
- A session can search for the word exited in its files again; only waiting on a background run's log in a loop is refused (3a6e6e2)
- Landing a move on a controller that already has a space of the same name keeps that space's folder whole in the workspace's trash and says so; the two repositories' files were mixed in one folder (a3a2949)

## 0.9.0-dev.4980: 2026-11-06

### Added

- Pre-releases of any name and a changelog that knows what each release carried: aerie version release --pre NAME cuts vX.Y.Z-NAME.N beside --dev, each pre-release takes Unreleased as its own changelog section and its notes, a stable release gathers every pre-release since the last stable into its own section, the fixes to what only they had left out, and a release is refused while a bug the last release carried has no Fixed line (aerie changelog missing, add --bug N, skip N) (3df9934)
- A pre-release of any name gets its page on the forge, marked a pre-release, where the space's CI does not make one, and AerieOS's dev channel and the stick maker take an rc or beta as they take a dev build; every pre-release is numbered by its commit, as a dev build is (c01abbf)
- On AerieOS the wired network card is a port of a bridge, br0, which keeps the card's MAC and the machine's address, so a VM on the LAN reaches its own host: a node VM on the controller's machine dials in, and one a move brings back finds its controller; the bridge is made once at a boot and put back if it gets no address, and VMs on the card move to it (238dbfd)
- A VM's Hardware dialog picks its network source (its space's network, the LAN, a bridge on the host or a libvirt network), its network model and its MAC, with Regenerate (7940597)

### Changed

- A move's bundle downloads as aerieos-move-DATE.aeriemove; a .bbmove from an older install still lands (ccf6e14)

### Fixed

- aerie changelog add named the current commit as well on a line that already named its own (0b19d80)
- A session's aerie output past 200 KB came back with its start cut off and no word of it, so a bug list printed as JSON on a node did not parse (61b68be)
- Editing a draft release's notes, or attaching its signed APK, could take its tag off on GitHub, so Publish and the next edit could not find it (028a05c)
- Restarting a session right after the controller was updated could end the new session as its terminal opened (2a4fc8e)

### Upgrading

- On AerieOS, the first boot after this update puts the wired network card in a bridge, br0, with the card's MAC: an address the router reserves for that card stays the machine's. Where the machine's address is set on the Network page, it moves to br0 by itself (238dbfd)

## 0.9.0-dev.4951: 2026-11-06

### Changed

- Projects are called spaces, since a space can hold code or only containers and VMs: every page, dialog and message says space, the Spaces page is at #/spaces, and a link to #/projects still opens it (da5e87e, e6e48f0)

### Fixed

- A dashboard page no longer reloads by itself when the machine's clock is corrected, which took what was being typed or pressed with it (ce458a5)
- A console password could not be set: the job always failed, so the screen could never be logged in to (39118b2)
- A machine with no NVIDIA card started with a failed unit at every boot (795590f)
- The Installed page and the Library offered Remove on the NVIDIA driver and container toolkit the AerieOS image carries, and drew them on a machine with no card (ac2ce10)
- The first-run page lost what was being typed each time it read the disks again (0b47c38)
- A move could not land from the first-run walk or Controller settings: the controller's own machine counted as another node, so it never read as fresh (c7feb1d)
- After a move onto a machine of its own, the spaces that ran on the old controller's machine still pointed at the old machine, which stayed on the Nodes page as one still to come (52c971a)
- The dock's line jumped back to its start whenever it redrew (1e941bf)
- On a phone the terminal's Keys and Commands buttons were different widths (b4b7e9d)
- Analysis with no scanner reports showed a red message that stayed over the pages opened after it (788484c)
- A home made by a BuilderBot image still greeted with BuilderBot at every start (5da10c0)
- The move walk's Land card said more than the walk needs, and the space folder's card had two primary buttons (4b6302d)
- aerie map could answer with a copy of a file left in a folder git ignores, ahead of the file itself (cd35f35)
- The sessions doc said each session's own network was a switch on a node's page; it is always on, with no switch, and fails closed (fc1e749)

### Upgrading

- Nothing to do for the rename to spaces: aerie's verbs and --project, the API's paths and fields and what an install stores keep their names, and old #/projects links open the new page (da5e87e, e6e48f0)

## 0.9.0-dev.4922: 2026-11-05

### Changed

- A share works as a NAS's does: a folder on a pool, internal until you turn Export on, then Private, Secure or Public, with each person read/write, read-only or no access, and editable after it is made. A share has no password of its own: each person signs in with their name and their sign-in password, or a separate one set on Profile (099ceeb)
- One rule for fields on every page: a label over its field, fields in a grid with room between them, a long form in groups; and the control fits the answer, so the time zone is a pulldown and a store's path suggests the node's mounts (e96124a)
- The first run on a machine of its own makes the disks, then gives the projects and containers a place by itself, with Shares as an optional step (d2859ed)

### Fixed

- An AerieOS machine lost its own node at every reboot: the agent and each account's home were kept in memory, and the page waited for ever. They now last, and a machine that lost them takes them back at its next boot (873803c)
- A first run on blank disks could not make anything: every blank disk read as holding data and Make it stayed dead, a machine with an SSD got half its storage, and the shares could not be made (d2859ed)
- Nothing could reach a share: Samba was never told of the shares file, a person's name was not mapped to their user, every imported password read as expired, and a file could not be saved over (099ceeb)
- The console password could never log in, since the image had no login program (873803c)
- VMs had no host after a reboot: libvirtd failed at every boot after the first (873803c)
- A new project left a stray folder beside it (78c7d97)
- This machine's Features said Storage and Shares were not installed on an AerieOS machine whose pools and shares worked, and its count said 1 installed above three (0ff1a80, 741c2d7)
- Home's containers tile said an unknown count as last seen on a fresh machine instead of 0 of 0 (95e19b2)
- The Containers page on the controller's own machine said to install Docker, which is already there, instead of saying containers do not run there yet and to enroll another machine (8687f19)
- The console password, the move landing and Storage's new pool, schedule and array forms were laid out unlike every other form, with pulldowns too long to read (ce9bfe3)

## 0.9.0-dev.4909: 2026-11-04

### Changed

- The first page asks whether you are moving a controller here, and yes opens a walk through it on the next page: what to have with you, the disks, where the projects and containers go, landing the controller, what comes after and the way back, in the order they have to happen and each done on that page. Every install takes it with the steps it has (b3d345a, ce7cd9e)
- This machine reads as one page: every section a card, each fact said once, labels lined up and the words cut down. Its sections about the stick are now Pool and projects, First boot and The old system's disks (d83bc4e)

### Fixed

- Move a controller here was never drawn on Controller settings, on any install, so a move onto a stick had no form to land on; Back up now stayed dead for the owner too, and a kept copy had no Download (1e5c2d6, 9cd0b52)
- Naming a projects folder took it from the system that had it, with no way back: that system could no longer read it. Who had it is now kept in the folder, Let it go gives it back, and root on the other system can run `.aerieos-give-back.sh` there (70ff89e)
- A pool adopted from another system can be a stick's system pool whatever its filesystem: a btrfs or XFS one was not offered, which left Docker and the VMs waiting (095dce1)
- The first-run page's links to This machine and the Storage page, and the held band's press, led nowhere while the page stood (b3d345a)

## 0.9.0-dev.4895: 2026-11-04

### Changed

- A store pointed at a folder that already is one is used as it is: AerieOS's marker in it, the node's own toolchain folder inside it, or the folder the page nested for the node before; nothing is nested inside and nothing brought across (c99eafc); the agent asks the same at apply time, so a setting saved before the controller could tell applies without a second save (f386579)

### Fixed

- A mount's state on the Storage section was cut off at a desk when it carried a fix (a stale handle, a mount that did not come up): the whole reason now sits under the mount's row, and the cell keeps its first words (bdad714)
- Enrolling a node again had moved its stores back onto the default paths, so the runner lost its JDK, the project's FTP server was not found and every toolchain read as not installed; the script carries the node's store paths and the agent keeps the ones its record has (88a2736)

## 0.9.0-dev.4885: 2026-11-03

### Added

- The doctor warns while /config sits on a FUSE share (a /mnt/user path): the state database there can come back older after a restart, and the line says what to map instead (25b29f0)

### Changed

- Enroll script on an enrolled node's row downloads the script at once, built from what the node was enrolled with (the system it runs included); the Features section's Enroll again is where an answer is changed (3d5f350)

### Fixed

- An enroll script run again on a node with a cloudflared door left the door restarting under the ssh session running it, which ended the session and the script with it; a door up on its token is left running (615323d)
- Just a token in an enrolled node's Enroll again dialog was refused as a second node with the row's name; it mints on the row (0b67ee1)
- A node whose newest token the controller does not know tries the one it was handed before, and takes a fresh one from there: a controller back from a restart with an older record had kept its nodes refused until each was re-enrolled by hand (ef2656d)
- The controller folds its write-ahead log into the database every minute and on a clean stop, so a restart has nothing to recover: with /config on a FUSE share (a /mnt/user path) a container re-created had come back with the state of the last fold, 25 minutes before, and turned every node away as unknown until re-enrolled (f80e647)
- Home's Getting started card stays put away once a node has dialed in: a node whose agent is quiet is still the first node, and Claude Code on it still installed; the card had come back at 2 of 4 whenever the nodes went quiet (46119a7)

## 0.9.0-dev.4875: 2026-11-03

### Changed

- Controller settings' Update checks is the clocks alone: when each check last looked and how often it runs; Check for updates stays on each thing's own page (Containers, nginx, Scanners, the Library) (801c19e)
- Move this controller reads as facts (new home, armed, nodes heard, last packed, what is in the bundle, the ask) with one line under them, and a dozen dense hints across the pages say their one thing in a line with the rest behind a help mark (1f42d65)

### Fixed

- Move this controller on Controller settings fills in after a reload and after Forget it, and keeps itself current while a move is armed (68851b8, be70d12, 1db8d53)
- The Update window is offered only on an install that updates itself (bare metal and AerieOS), and its boot-menu field only on AerieOS; the container edition's image is pulled by whatever runs it (5f020a1, 1db8d53)
- The color scheme picker's chosen tile shows its scheme's own colors; the page's pressed-button fill had painted the Default tile copper (df0f1c7)
- AerieOS printed 'No changes allowed in reconfigure' on the console at every boot (2d67d9e)

## 0.9.0-dev.4858: 2026-11-03

### Added

- A project with no repository is a place to run an agent that builds containers and VMs: Start agent on an empty project's card starts a session in a plain folder of the project's own, with no git and no notebook, briefed that its work is containers (aerie container new) and VMs (aerie vm); git, the build, test and notebook verbs are refused there with why, and the card's Settings opens the project's own settings as a dialog, with each repository's git, build, files and snapshots left to its notebook (1619322)
- A project's Agents may dials are the defaults for every repository in it: a notebook's Permissions view starts each dial on 'as the project' and sets one apart only when picked, so a new repository takes the project's permissions until somebody says otherwise (52d4ee9)

### Fixed

- The dashboard could answer an error while a project was being deleted, if a status read was going on at the same moment (6b7a26f)

## 0.9.0-dev.4852: 2026-11-03

### Added

- A node's Features section marks an NVIDIA card for a VM: from the next boot vfio-pci holds it, one VM takes it under Hardware, and the machine and its containers do without it until it is unmarked (9a90fa8)
- A container is given the machine's GPU from its settings on the Containers page: an NVIDIA card through the container toolkit, an AMD card or APU through its render devices, for every service of it from the next build (946f98d)

### Fixed

- The first run's Your disks step leaves the disks a stick's plan adopts alone: each is listed as the old system's, with no box, and Make it never sees them; with every disk theirs the step points at This machine's Disks from the stick (565fc4b)
- AerieOS carries the Realtek and Broadcom network firmware, so a board with one of those chips no longer boots saying its firmware could not be loaded (565fc4b)
- Install on IOMMU, Storage, Shares or UPS in a node's Features section lands: the agent refused every feature but VM host and the firewall as 'not a feature verb' (9a90fa8)
- This machine's From the stick section marks the array, the pools and the shares done once they are adopted or served, instead of saying they are waiting for good (f0d0d47)
- On an AerieOS machine the Nodes page says the machine is its own node and where its page is, instead of 'No node yet' (f0d0d47)
- A move's landing cut midway (a power loss between its steps) is said on the bell, with where what was there is kept and that landing the same bundle again finishes it (f0d0d47)
- A landing says when the carried install key could not be taken because the new home's key is set in its environment, and what to set (f0d0d47)
- A moved controller's band says the way back: its bundle still downloads and lands on a fresh install (f0d0d47)
- A cache disk an old system kept in its array's cache slot is offered for adoption as a pool (f0d0d47)
- Four refusals on the adoption path say what to do: a disk with no filesystem UUID, a pool's name that cannot be mounted here, a prepared configuration that could not be read, and a stick with no room for a static address (f0d0d47)
- Forge measure asks the git door whether a project's token may push, so a fine-grained token an organization has not approved no longer reads as able to push until the push itself is refused (b0be3a2)
- On the first run's disks step a disk's checkbox sat on a line of its own above the disk's name instead of before it (46ee70b)
- On Windows the USB maker's write could stop at 'access denied' after the stick's partitions were cleared: it now opens and locks the stick again and goes on where it was (401400a)

## 0.9.0-dev.4818: 2026-11-02

### Fixed

- The USB maker and the installer take the newest published build that carries their file, by its exact name: a dev build from before the name carries builderbot-os and builderbot-controller files, and the maker took one, asked for an aerieos-os image that was not there and stopped (84604c8)
- On Windows the USB maker's first write after the stick's partitions are cleared no longer stops at 'the device is not ready': the write waits for the stick for up to thirty seconds, and a Windows refusal is said in Windows' own words (84604c8)
- A stick's first boot sets the hostname and the time zone its prepared configuration names; they were left at aerieos and UTC, with both under failed on This machine (84604c8)
- The Storage page shows a disk as mounted as soon as Disks from the stick has adopted it, instead of 'not mounted' until the hourly walk or Measure now (84604c8)
- Serve the shares on This machine no longer refuses a share for a person who has not signed in yet: their user is made on the machine when the share names them, and they reach it over SMB once their password is set on Profile (84604c8)
- A release is no longer refused for 'uncommitted changes' over files git does not track; a changed tracked file still refuses it, named (84604c8)
- A dev build's files all land on one release: the apps, the controller bundle and the OS image each found the tag's draft among the drafts, where two drafts had been made for one tag (84604c8)

## 0.9.0-dev.4809: 2026-11-02

### Added

- The roadmap's steps move between items without losing anything: aerie roadmap step mv takes a step to another item whole, split makes new items from an item's steps, fold makes an item a step of another, and each step keeps the number it was first given, so aerie roadmap show finds it by that number wherever it is now; on the page a step has Move to, an item Split and Fold into, and in reorder mode a step drags onto another item (3b4d293)
- AerieOS has a way in at its screen: a console password set on This machine logs in as admin with sudo, and the boot menu's Rescue entry opens a root shell at the screen when nothing else answers (6e8e123)
- An installed AerieOS takes over the disks another NAS made as they are: each data disk found by its serial and mounted with its own filesystem at its old path (read-only by default, writing nothing at all), the parity disk left alone, the pools writable, the merged folders made again, the shares served as they were, and the containers and VMs that ran brought back with the exact images they ran and started with the machine where they were (This machine, Disks from the stick)
- The image is tagged :dev when a release or dev build is published, so an install can follow the dev channel by its compose file or template (1b8ce1d)
- aerie version release --withdraw TAG deletes a published release and its tag together, and the tag in the project's copy, so the number can be cut again; it is always the project owner's answer on the bell, and a tag whose release is already gone goes alone (7a8e367)
- aerie version rehearse runs every build a release's tag runs on the pushed branch, publishing nothing, with a summary of the files the release would carry, so a release is tagged once it is green (7a8e367)
- A release can be signed with an offline release key (tools/release-sign.py): AerieOS's updater, the stick maker and the installer refuse a release the install's own config/release-signers does not verify, so a change to the repository or its CI cannot hand an install an update (7f98d53)
- AerieOS keeps the versions an update replaces, the three newest by default: each is on the boot menu under Older versions and on This machine, a visit lasting one boot with the configuration as it was (300599f)
- On a bare-metal or USB install, plain http://the-machine/ finds the dashboard: a redirect on port 80 until nginx or anything else takes the port (2a102c2)
- An agent works the project's git host through `aerie forge`: pull requests (list, view, create, comment, review, close, merge), issues, CI runs with their logs, reruns and dispatches, and releases, one set of verbs on GitHub, GitLab, Gitea and Forgejo, each run on the controller with the project's access token, which never reaches a session. The token is measured on the host without changing anything; the project's Permissions view gains On the git host, each ability with what the token allows and an Allow or Deny over it (merging starts at Deny); every session is told at its start what it may do there and what to ask for; and *Which permissions?* beside the token field opens the new git hosts page, the table of what to enable on each host. (3113eeb)
- A machine that is its own controller sets up its disks in its first run: you say how many disks may fail, it picks a ZFS layout or an array with parity from the disks there and says how much you can use and how it grows, names every disk it erases before it writes, and makes the Media, Backups and Projects shares after. (386d43e)
- AerieOS's console shows AerieOS's logo above the login prompt at every boot, with the release it runs and the address to open the dashboard at; the installer opens on the same logo. (68ba427)
- A tool pack or a catalog app can carry its own icon: `icon` in `bbtool.json` or `bbapp.json` names a PNG, WebP or SVG file in it (64 KB at most), which its Library card shows in place of its kind's glyph. It is read at the commit the pack is pinned to and shown only as an image, so an SVG's scripts never run. (fe8d6df)
- Two release channels: the releases as published, and a dev channel of the pre-releases CI publishes from a dev build (a vX.Y.Z-dev.N tag, the same files, never the latest), picked under Controller settings, Updates, where an install offers it; aerie version release --dev cuts and pushes such a tag (8228751)
- Moving a controller to another home without losing its nodes: Prepare to move under Controller settings arms the move and shows a move token once, with no life on it, so a controller is prepared days ahead; every node hears the new address and a challenge of its own on each hello from then on, and the section says how many have; the bundle (the state, the deploy key, each store, the repositories and the install key as ticked, each with its size) is packed fresh each time it is downloaded; the new install's first page (Moving a controller here?) takes the token with the old controller's address and pulls the bundle from it, or with a downloaded bundle, holds it to the version gate, restores it and restarts; the landing is told both ways under the move key, so the old controller marks itself moved whichever side was up; it is read-only after, saying where it went, and tells a node that comes late its own challenge, so it knocks and follows like the others; the new controller's Nodes page lists the nodes not yet here with one line each (builderbot-agent follow) for a node that outlived the old controller, never enrolled again (72d59c6)
- Power under Controller settings on a bare-metal install and AerieOS: Restart and Shut down for the machine the controller runs on, the same verbs This machine has (72d59c6)
- A held start on a bare-metal install: after a shutdown that was not clean, or when hold the next start was ticked beside Restart and Shut down before a restart, the install comes up with the dashboard, its agent and the network and nothing else (no agent session starts; a shell still opens) until Start is pressed on This machine, a band on every page saying it is held and why (0a822e8)
- This machine: on a controller installed bare metal the computer it runs on has a page of its own, first in the rail's Controller group, with what the machine is, the Updates section and everything a node's page draws (health, projects, sessions, features, storage, network, reboot and power off); it is no longer a row on the Nodes page or in its picker, and a project's node picker names it This machine (ae919d3)
- A bare-metal install updates from the page: a newer release is a line on the bell and an Updates section under Controller settings, Update runs the installer through the machine's own node (its root agent, never the controller's account), the release's controller bundle is fetched from the release and checked against its sha256 and its build attestation, and a new release that does not answer is rolled back by itself; each release now publishes builderbot-controller-X.Y.Z.tar.gz with its sha256 and attestation (2df7ee8)
- Tests run on a node picked for them: a project's settings gain a Test node beside its nodes, and with one named aerie tests run, aerie dashboard test and the gate's suites run there as a job (this tree snapshotted, as a build travels), with as many workers as that node's cores and memory allow, the lines streamed back, the run recorded and a covered run's counters merged here as a local run's are; a run behind another there says how many jobs are ahead (725635f)
- USB devices to VMs: a VM host's node page gains a USB section listing each device the machine has (name, vendor and product, serial, port, speed, the driver holding it) with what holds it, Give to a VM attaches it live to a running VM and writes it into its definition (a stopped one has it from its next start), Take back detaches it, a device is found again by its serial after a replug or a reboot and by its port when two are alike, a device the host boots from, serves storage on or has in a pool stays the host's with why, the VM's row names what it holds, and aerie vm devices and aerie vm usb let a session list and ask, held for an administrator on the bell; the section's Controllers list each USB controller with what hangs off it and its IOMMU group, given whole through the VM's Hardware dialog unless something the host needs shares the group; the Features section's IOMMU puts intel_iommu=on or amd_iommu=on with iommu=pt on the kernel's command line and asks for a restart (afbb962)
- Every notebook record prints whole as JSON, YAML or Markdown (--format, or --json) on aerie roadmap, bug, rules, wiki, design and map, from one serializer with a format number in each document, and the same formats come back in: aerie roadmap add --from FILE and aerie bug add --from FILE add the records in a file, and aerie roadmap apply FILE writes an edited show back, refused when the list moved since it was printed; the code map reads data files too, so aerie map find DASHBOARD_PORT names every file a setting lands in and aerie map who-calls DASHBOARD_PORT where the code reads it (3b4d293)
- A model router on a node: a node's page gains a Model router section that deploys LiteLLM there with the provider keys you give it (Anthropic, OpenAI, Google, OpenRouter, xAI, and any OpenAI-compatible endpoint under a name of its own), kept sealed on the controller and never in a session's view, Ollama beside it where you turn it on with its models pulled and removed from the section, and the projects allowed to use it, each handed the router's address and a key of its own at a session's start so its spend is its own; the models the router knows, with their context and price, and each project's spend are read from the section (a82d20e)
- Any model as a fifth coding agent: OpenCode, pointed at a node's model router rather than signed in to anybody, offered by Start as Any model with the router's models (their context and price where known) and started with a config of its own (the router as its provider, the briefing as its instructions), its guards a plugin of AerieOS's calling the same hooks as the other agents', its conversations exported into the transcripts; the Library installs and updates it as the others; the picker marks the models walked with it and says when one's context cannot hold the briefing, and its tab on the dock says the project's spend through the router and a local model's tokens per second (a196894)
- The bell reaches you elsewhere: Profile's Where the bell reaches you takes email (through the SMTP server under Controller settings, Mail), a webhook, ntfy, Gotify, Pushover, Telegram, Discord or Slack, each with the kinds it takes (an ask waiting on you, what a node needs, a red CI run, an invitation, a file changed in two places) and a quiet window; a row goes once and not again while unchanged, Test checks the way, and a token or address is sealed under the install key (c41c804)
- A Scanners page in the Containers group beside nginx: AerieOS's own static analysis scanners (Semgrep, Trivy, mobsfscan) deployed to each node that holds projects as a compose project with their versions pinned, run there on one schedule (daily, weekly, monthly or a timetable of your own, and Run now) over the projects whose node it is, each node sending its SARIF up to the controller so nothing is mounted for it; the page says each node's state, Update when newer versions are out (checked weekly), the last run with its log, and the projects nothing covers with why; a failed run and versions behind are on the bell (12af2fa)
- The threat model is written down in docs/security.md: who is trusted for what, what each store protects and does not, what an unlock gives up, and the line each hardening step closes (1493a5c)
- A person's key store opens less at a time: a token is opened per use for the window picked on Profile, Your key store (a quarter of an hour, an hour, eight hours, or while signed in), Lock lets go of everything opened, and Uses of your tokens lists each opening with what it was for; git is handed an opened token for that window and never opens the store itself (da2e647)
- A key of the person's own: Hold the key yourself on Profile moves the key store under a passkey (one that answers PRF; a new passkey asks for it) or a key the person keeps, which this AerieOS never holds, so not even its owner opens what is in it; it opens only while they unlock it, their pushes and pulls say when it is locked, a terminal on a node asks for the unlock first, the tokens projects run CI watching and releases with go to each project's own keeping at the move unless kept, and Give the key back moves it under the install key again; a device signed in as the person may unlock with the key they keep (da2e647)
- A browser's sign-in is bound to the browser it was made in: its cookie presented from another browser is refused, Profile's Signed in as you lists each browser signed in as you (its system and the address it came from) with Sign out, and Controller, Audit is who did what to this install, newest first, narrowed to a person or a machine (75aaf5f)
- The nginx page gets certificates from Let's Encrypt: Get one from Let's Encrypt asks for a hostname's pair by an HTTP-01 challenge the node's nginx answers or a DNS-01 record written through the Cloudflare API token, keeps it like a pasted pair and renews it thirty days before it ends, with the result on the bell (ccb1e29)
- AerieOS, the appliance image the installed editions are made from: Debian stable pinned to a dated snapshot with ZFS built against its kernel, the controller staged in as a bare-metal install lays it out, a read-only root in two slots so an update is a whole image and a bad one falls back, GRUB for UEFI and BIOS, /var and the changes to /etc the only things that persist, and the machine its controller's own node at its first boot; built by image/build.sh, in CI on every release tag (docs/image.md) (03d24cd)
- VMs on the controller's own machine: VM host installs on a bare-metal controller's machine too, its VMs run through the node's root agent with the jobs account kept out of libvirt's group there, and the VMs page lists for an administrator the domains a node's libvirt has that AerieOS did not make, under Not AerieOS's, read-only (c641b4b)
- AerieOS in a VM: a VM installs from the ISO as a machine does, so a hypervisor is the easiest place to try it; a release carries the OS as two files, the ISO and the USB stick's image (14f007e)
- AerieOS updates from the page: on a machine running the image, Update under Controller settings fetches the release's ISO, checks it against its sha256 and its build attestation, takes the root, kernel and initrd out of it, writes the slot not in use and names it for the next boot, the restart yours from This machine and the slot running now kept to fall back to; an offline machine takes the same files from a folder; an Update window under Controller settings applies a newer release by itself at an hour, daily or one weekday, off by default (b583bae)
- AerieOS installs from an ISO: it boots the same root live with an installer on the console that asks for the disk (everything on it lost, said first) and the features to turn on at the first boot, lays the disk out with the very script that made the image, the data partition grown to the disk, and restarts into the machine as its own controller and node; the ISO's second entry boots the live system without installing (b2cab06)
- AerieOS on a stick runs from memory: with the switch set in GRUB's environment the slot is copied into memory at boot, exactly its bytes, and the system runs from the copy while the stick keeps the configuration apart from both slots; the slot tool reads and sets the switch (e0d7654)
- An AerieOS update boots on trial: the slot an update wrote boots as a trial, the health check marks it good once the dashboard answers and the agent runs, and a second boot without that word goes back to the slot before by itself, said on This machine; the boot menu names each slot's version and offers Safe mode, which brings up the dashboard and the shares and starts nothing else (the start is held); the controller's configuration is copied before an update, kept beside the old slot (668715b)
- This machine sets the machine's name and time zone: a Name and time section on the controller's own machine, each set on the machine by its root agent, the zones offered as a list to type into; the first-run page's This machine card says the name, the address and the clock's zone, and where to change them (b18d6fe)
- The Storage page lists the controller's own machine's disks: each by name, model, size, serial, spinning or solid state and what each partition holds, with SMART's health, temperature and hours where the machine has smartctl, the system disk marked; read before anything is written to one (c56141b)
- Storage and shares are features of the controller's own machine: its Features section installs ZFS, mergerfs, SnapRAID and SMART as Storage and Samba and NFS as Shares, each with exactly its packages, removed with them and refused while a pool or a share stands; the row says which tools answer (6c8a995)
- Shares on the Storage page: the controller's own machine's SMB and NFS shares, each a folder on a pool given to the machine's users or to everybody as a guest over SMB and to named clients over NFS, read-only or not, with Remove; every press a job the machine's root agent runs, which writes AerieOS's own share files whole and tells Samba and NFS to read again (a041fd2)
- The configuration backed up onto the machine and found again: with a backup password set under Controller settings, a sealed copy of the state (the same bundle a move carries) is written onto every pool of the controller's own machine and under the state after every change, the five newest kept and each downloadable, and a fresh install's first page offers Restoring a saved configuration: a copy found on its disks or one you kept, and the password, and it becomes the controller as it was (c86dcfe)
- The USB stick maker: tools/builderbot-stick.py writes a release's stick image onto a USB stick on Windows, a Mac or Linux with nothing but Python's own library, lists the removable disks and never writes the system disk, fetches the image with its sha256 and checks it, says what is on the stick is lost, writes the disk whole and reads it back; the release carries the stick's disk beside the ISO, the slot loaded into memory at boot (6a559f9); it writes the newest release when none is named, and `--set KEY=VALUE` puts a line in the stick's builderbot.env as it writes: TZ, BB_RELEASE_LINE, and the network settings BB_HOSTNAME and a static address (BB_NET_ADDRESS, BB_NET_MASK, BB_NET_GATEWAY, BB_NET_DNS) the machine takes at each boot in place of DHCP; each boot grows the stick's data partition to the stick's size, `BB_DATA_MAX` capping it; on a stick boot the logs and the journal are kept in memory and docker, the VMs, the toolchains and the projects write to a system pool picked under This machine's The stick, which also says what the stick has written; `--config FILE` puts a prepared configuration on the stick (the machine's name and time zone, the owner, the people), which the first boot applies before anyone signs in and says on This machine (c014595)
- ZFS pools on the Storage page: the controller's own machine's pools as zpool says them (size and what is used, health, the members by layout, the last scrub), each with Scrub, Export and Destroy, and a new pool made from a name, a layout and the disks it takes, each named by model, size and serial and said again before anything is written; every press a job the machine's root agent runs, the system disk never offered (0cae2c5)
- Snapshots of the controller's own pools: the Storage page's Snapshots section counts each ZFS pool's snapshots by kind, takes one now, rolls a dataset back to one (its name typed again) or deletes one, and saves a schedule per pool (hourly, daily or weekly, with how many of that kind to keep; the oldest past that goes as the next is taken), each a row on the Schedules page that runs as one of the machine's own jobs rather than a script (b25236b)
- People on shares: a share on the controller's own machine is given to AerieOS accounts and roles by name (a role names everybody holding it now), each person sets an SMB password of their own on Profile, where Your shares lists the shares named to them with the address to map each by on Windows and a Mac, and a share can be a Mac's Time Machine target (e9c5e12)
- An array of mixed disks on the controller's own machine: the Storage page's Array section makes one of data disks of any sizes (each its own xfs or btrfs filesystem, pooled into one tree by mergerfs with the policy picked for where new files land) and one or two parity disks kept by SnapRAID, adds a disk, replaces a slot's disk with its files rebuilt from parity, runs a sync, scrub or check now and schedules the sync and the scrub as rows on the Schedules page; parity is periodic, which the page says, and destroying the array leaves every disk's files readable on any Linux (14f007e)
- Disk health on the bell, and disks spun down: a disk SMART calls failing, a disk running hot, a pool not online or an array disk gone on the controller's own machine is a row on the bell (a kind of its own under Where the bell reaches you, so it can go out by email or a push) that leaves when it stops being true, and This machine's Name and time gains Spin down disks, which stops the spinning disks but the system's after the idle time picked and sets it again after every boot (5d14606)
- A UPS and the system's own updates on This machine: the UPS feature installs NUT for a USB UPS, the Power section shows its charge, the minutes left and the load, the bell says when the machine runs on battery or the battery is low (sendable by email or a push), and NUT shuts the machine down cleanly on a low battery; on a bare-metal install that is not AerieOS, Updates under Controller settings also counts the system's own package updates once an hour, says which are security ones and whether a restart is needed, and applies them with apt from the page, restarting after when asked (7918b2d)
- Reporting on This machine: the controller's own machine's CPU, memory, network in and out, disk reads and writes and the CPU's and disks' temperatures are kept for weeks at falling resolution (five-minute means for two days, hourly for two months) and drawn in a Reporting section over six hours, a day, a week or a month, the hour's charts unchanged (0778cbf)
- Other disks and shares on the Storage page: a USB or eSATA disk plugged into the controller's own machine, or an SMB share or NFS export on another machine, is mounted at /mnt/other by name as a backup target or a source to copy in, never pooled, with Eject unmounting a disk so it is safe to pull; the record is the controller's, a share's password sealed under the install key, and the machine's agent follows it within a minute (8aa403b)
- Backups off the machine: the Storage page's Backups section copies a folder on the controller's own machine (a pool, the array, the controller's state) to another place (another pool, the array, a disk or a share under Other disks and shares) with rsync, each run a dated folder sharing what did not change with the run before and the oldest pruned past the runs kept, run now or on a daily or weekly schedule that is a row on the Schedules page; the last good run is a tile on Home, and a run that failed or a scheduled backup two days without one is a row on the bell (4df8513)
- Pools by purpose: a new share picks the pool or the array it lives on and names its folder there, and a pool of one disk (an SSD holding the hot data) gets a one-press nightly backup to the array under Backups, so a dead disk is restored from last night's run; no cache tier and no mover: writes go to the pool a share names (f8f7751)
- Encrypted pools: a new pool can be made with ZFS native encryption under a passphrase, its key either kept on the machine sealed under the install key (the pool unlocks at every boot, the disks unreadable pulled from it) or asked for on the Storage page after every boot (the whole machine taken is covered too), the choice said with what each protects against and changeable later; a locked pool is a row on the bell and its shares say so rather than vanishing, and Safe mode boots with every pool locked (3c6c521)
- Apps a NAS runs: New container on the Containers page offers a catalog of ready apps (Jellyfin, Plex, the arr stack, qBittorrent, Immich, Nextcloud, Home Assistant, Syncthing), each filled in from a few blanks (its data folder, its media or files folder, the user it runs as, the time zone, its port) into a compose file pinned to a tag and an environment the Create makes as any container, reached on its port on the node and put behind a hostname and a certificate on that node's nginx page (1fc3563)
- A VM may belong to the machine rather than a project: Belongs to on New VM offers This machine's own to an administrator, for the NAS's own apps and desktops (a Home Assistant VM, a Windows desktop), grouped as such on the VMs page, administrators' alone and never a session's (04c0799)
- One manifest for everything: every shipped toolchain and every coding agent is a pack in bbtool.json's format under packs/, tagged official and bundled with the release for an install with no network, a toolchain's recipe under shipped and an agent's adapter (how it installs, updates and signs in, how it takes the briefing and AerieOS's guards, where its conversations are) under agent; an agent that cannot take the guards is not listed, and aerie lint holds the packs to the tables they are written from (3aa2613)
- The vetted catalog's signed index: AerieOS reads the catalog's index.json and index.sig from the address under Controller settings (the public builderbot-catalog by default), checks the signature against the maintainers' public key the install ships before reading an entry, refuses a tampered or re-signed index and keeps the one before, and puts a pack the catalog withdrew on the bell for every install that holds it; each entry pins a pack to an exact commit and its archive's sha256, never latest (c9eebb7)
- Install from the vetted catalog: the Library lists the index's packs with their tier, each Install opening the Add tool pack dialog on the commit the index pins with the archive's sha256 checked on the way in, Look before Add as always; every pack's row says its tier (vetted, or by URL), and a withdrawn pack is said and not offered (a196894)
- A project's FTP access can be kept on for an hour, a day or a week, then turns itself off
- A controller moved onto a bare-metal machine keeps the node that machine already is and a stick's plan of disks to adopt (a94c440)
- A project can list the files each release must carry in .release-files; the controller checks every release against it once CI has had three hours, and a release short of a file is a red row on the bell naming the file and why (7a8e367)
- On a USB stick, This machine can name a folder already on the machine's disks as the projects folder, so a controller moved there works on its projects where they are, with nothing copied (7c24926)
- On a USB stick the projects are never kept on the stick: until a system pool or a projects folder on the disks is named, no project is made, cloned or moved in (7c24926)
- A move onto a USB stick lands from Controller settings, Move a controller here, once the disks hold the projects, spooled and unpacked there; a landing without room says so before it takes the bundle (7c24926)
- Every release starts as a draft: the Artifacts view's Drafts shows its notes to read and correct, and Publish makes it public once its files are all there (c4879b7)

### Changed

- Any install picks its update channel under Controller settings, Updates, and a dev build follows the dev builds until another is picked
- The default theme is blue and copper: navy surfaces, a cerulean accent, blue words and warm copper on what is pressed, and the mark with them; a check that passed stays green
- BuilderBot is now AerieOS, at aerieos.org, with a new mark: a raptor with its wings swept back, which is also the letter A
- The command is aerie, in every shell and session
- The container edition is called Aerie Workshop: it is the AI workshop alone, and the storage comes with AerieOS on a machine of its own
- A session's aerie version release from a branch other than main makes a dev pre-release unless --stable is said, and its first line names the channel the release lands on (7a8e367)
- aerie sign release waits for its look and says what it found, run by run, or why it found nothing to sign (7a8e367)
- A dev build's release notes list only what changed since the last published release (37e8e97)
- Every page's top reads in one order: a notice, the page's head, its number tiles, then the search with the page's buttons at its right, the filter chips under it and the small jump chips over the sections they lead to; a notebook view the same, its tiles first. A single action sits in its head's top-right corner or beside the words it belongs with, never on a line of its own, and on a phone the search keeps its buttons on its line while they fit. (61c8237)
- The Machines, Build and Containers headers keep one node for every one of their pages, and no page names that node again under the header. (61c8237)
- A page's state reads as a state pill, an update check is Check for updates everywhere, Users and Roles have a head with their counts, empty lists say so in one quiet line, and the Phone page is two plain steps, Connect and Pair a new phone. (61c8237)
- AerieOS's mark is the robot head in isometric line work, in the mark's greens: the big mark at the top of the README and the About screen, the solid small one as the favicon, the top bar's mark (in the theme's color, red while the controller is away) and the phone app's launcher and status icons (a5fe690)
- The Machines, Build and Containers groups each wear one header over their pages, in a project's shape: the node picked once where a project's name is, with when it was seen, where it dials in from and its agent beside it, the group's sub-nav under it with the group's own actions at its right (Machines: Create sandbox VM and Enroll node); every page of the group follows that one pick and carries no picker of its own, the Containers page's search growing into the picker's room, and a sub-tab says not here when the picked node lacks what it needs (nginx not deployed, no Docker, no Android tools or adb, no CI runner yet); a notebook's restart note is a band between its header and its view strip, put away with its x for as long as it says the same (05dd7bb)
- A Network page in the Controller group says how the controller is reached (its address and port, what it is served over, which nodes dial in and from where), and Connection and Reach from outside live there now rather than under Controller settings (0602655)
- The repository is laid out by what each part is: the companions a person installs live under apps/ (apps/android the phone app, apps/vscode the editor extension, apps/windows the Windows companion) and each place the container edition installs under platforms/ (platforms/unraid/builderbot.xml, the Unraid template, which moved there with no copy at the old path: a template installed from the old raw URL is pointed at the new one by hand, once); the installed edition's own parts land beside them as they are built; release assets keep their names (e4bacde)
- Every git action is a person's, with their own token: each person gives a project their own token for their pushes, pulls and releases, used only while they are signed in on a browser or a device, and the project keeps none of its own; its settings list who has given one, the Git view says whose token a press would use, a session whose person is signed out everywhere is told that aerie git waits for them, and watching CI pauses, said on the project, while nobody who gave a token is signed in (46493b1)
- Update checks under Controller settings: each check AerieOS makes by itself (a newer AerieOS, the container images, nginx, the scanners, the Library's versions and catalog) daily, weekly, monthly or off, with when it last ran and Check now; a node's own version check is its row's Version check. A newer AerieOS is now looked for weekly rather than daily, like the rest (b0eb924)
- The Library: one page under Build for everything an AerieOS installs or runs on a node (the coding agents, the toolchains, the tool packs, the apps a NAS runs and the companions for your own machines), each a card with its tier (official, vetted or sideloaded), what it is and one Install, Update, Remove or Download; a card opens on its whole description; a search box and chips by kind and tier; Add your own takes a tool pack or an app's compose file of yours, looked at before it is kept. The Toolchains, Agents and Apps pages are this page now, and are gone: the Library offers, the Installed page under Machines holds, a companion's download is a Library card, and an address naming one of the old pages opens the Build group. (2083e35)
- A tool pack may name the AerieOS release lines it works with: one that does not name this install's is not added, and one held that stops fitting after an upgrade is said on the bell (a05dda7)
- A tool pack says what it touches (the hosts its install fetches from, and whether it needs root), shown on Look; one that needs root is added by an administrator alone (e3e4592)
- A session can look through the vetted catalog with aerie tool search and ask for a tool pack with aerie tool install, as a new Install a tool pack setting under Agents may says (ask by default: a person who may curate the catalog answers on the bell) (ef5b215)
- A tool pack names its system packages for each package manager (apt, dnf, pacman, zypper, apk), as the shipped toolchains do; a node whose manager it names none for is told so on the pack's card and its Install there is refused, and Look lists them (8aed56e)
- A mirror of the vetted catalog for a controller without the network: tools/catalog-mirror.py makes one on a machine that has it, and Controller settings' new Vetted catalog group imports it (refused unless the index is the maintainers' and complete), the Library then reading its index and installing its packs and apps with nothing fetched; the same group sets the catalog's address, and the stick maker's --mirror carries one on a USB stick, imported as the controller starts (30d91f3)
- Catalog update: a tool pack kept from the vetted catalog offers the newer commit a later index pins on its Library card, the dialog showing what it changes before Update keeps it, its tier kept (9e48fd2)
- Docker apps in the vetted catalog: an app entry is an Apps card on the Library, and Install fetches it at the commit the signed index pins, keeps it and opens New container with it picked on the Library's node (25ae3ea)
- A pack's setting may be each person's own: a config field with `"scope": "person"` is set under Yours on the Installed page's row by anyone who works on that node's projects, sealed under their own key and read by their own sessions' verbs (8f2fabf)
- Configure on the card: a tool pack says in its manifest what it asks for on a node (keys, choices, a list of endpoints, a switch, the projects allowed), a new Installed page under Machines, with the node picked, lists what the Library put there and draws that form on each row, keeps the answers sealed and hands them to that node for the pack's verbs; an agent's sign-in, a toolchain's system packages and Remove live there too, the Library's cards showing the catalog's entry alone; the Model router is installed from the Library and configured on Installed, and its section leaves the node's page (5155820)
- A person keeps one token for each git host and sign-in: a new one replaces the one before in place, every project using it moves to the new one, and the older tokens an install already kept for the same host are let go at the upgrade (fb7bd4d)
- A chip that narrows a list moves it: what stays slides to its new place, what the chip leaves out fades away and what it brings fades in, on the Library's cards and every page with chips (3279319)
- On the Library the source chips count within the kind picked, so picking Apps says how many apps each source has (4330d70)
- The NVIDIA driver's card and row say installed and in use where they said running the card, and an installed card or row says so in green (bc71c74)
- A project's Agents may says what each of its parts is for: Coding agents says Claude always may and an unticked agent does not start there, Start opens and Sessions each carry a line under them, and each agent's guards fold under How each agent is guarded (6ae825f)
- Pages read alike: sizes say their unit after a space and in TB past a terabyte, a list narrowed two ways shows one All with the second row starting at Any source or Any version, a view's status line is a note unless it says what stops a press, the Wiki view's controls are one row, Commit all and the Design view's new page sit on one line, and where any coding agent is meant the page says agent (56bc704)
- A project's Permissions, On the git host: Change CI workflow files set to Deny now refuses a session's push that changes a workflow file (a workflow runs with the repository's secrets); Push branches, Read the code and Publish and edit releases have no switch there any more, each showing the setting that governs it (Pushing, or Agents may: Tag and publish a release), since a Deny on them was told to sessions but never enforced (30cba84)
- The :latest image is now the newest published release, moved when one is published, where it followed every push to main; :main follows main, and :dev and :X.Y move when a release is published (c4879b7)

### Security

- Every seal is on vetted cryptography: what the controller keeps sealed (the accounts' keys and key stores, the signing keys, the settings' secrets, two-factor secrets) is ChaCha20-Poly1305 under a key HKDF derives from the install key or the account's, and a node seals the coding agents' sign-ins with X25519 and ChaCha20-Poly1305, all from the cryptography library in the image and on every node; what was sealed the way before is sealed again at the next start, and on a node the next time its person opens a terminal there, and the old format is still read this release (1e534c6)
- The dashboard is served over https where it can be had: Controller settings' Connection section picks http, the install's own certificate (made at the switch, its fingerprint shown for the phone and the companion to pin, its private key sealed under the install key and listed on the Keys page) or a Let's Encrypt certificate for the controller's hostname by a DNS-01 record through the Cloudflare API token; one port serves both, so a node keeps dialing http while a browser gets https; a fresh install starts on http, and the Doctor and the section say so until https is on (e6d74b8)
- The page runs only what it ships: a Content-Security-Policy allows the page's own scripts and styles and nothing inline that is not in the file by its hash, each script tag names its file's integrity, cookies are SameSite=Strict, and what a browser refuses under the policy is kept and said by bb doctor (41d8fe9)
- The dashboard and the node agent keep the keys they hold out of core files and swap: neither writes a core dump or can be read by another process of its user, each locks its memory where the memlock limit allows (docker-compose.yml, the Unraid template and the agent's unit raise it, and bb doctor says when it could not), and a key or an opened sign-in is zeroed once let go (b2635de)

### Upgrading

- AerieOS starts here. Nothing upgrades from BuilderBot 0.8 or earlier: install fresh, and add your projects again from their repositories
- The command is aerie, and bb is gone
- The image is ghcr.io/aquilaelabs/aerieos, the repositories are github.com/aquilaelabs/aerieos and aerieos-catalog, and every download is named aerieos-*
- The Android app is org.aerieos.app and the VS Code extension aquilaelabs.aerieos: install them new and pair or sign in again
