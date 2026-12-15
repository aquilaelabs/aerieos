# The agent skills AerieOS ships

Each folder here is one agent skill: a `SKILL.md` a coding agent loads when
a task calls for it. They travel to every node with the rest of what a
session runs from, and a session of any agent that reads skills finds them
among its own on every space, unless the space's settings leave
**AerieOS's own** unticked among the agent skills its sessions are given
(docs/tool-packs.md, Agent skills).

They are procedures, never rules: what must hold in every session is a
house rule, which is always in a session's briefing. A skill here is
written for any coding agent, names the `aerie` verbs as the briefing
does, and stays short enough to be read whole each time it is used.
