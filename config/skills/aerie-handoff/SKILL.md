---
name: aerie-handoff
description: Leave a piece of work so that the next session, or a person, can pick it up without this conversation. Use when stopping with work unfinished, and when asked to hand over or wrap up.
---

# Handing work on

The next reader has the repository and the space's notebook, and nothing of this conversation. Prove what you finished before you hand it on.

1. **Say what is committed and what is not.** Whether you commit is what the space's house rules and the person say; work that is not committed is named in your reply with its files, never left silent.
2. **Put the state on the record, not only in your reply.**
   - Steps finished: `aerie roadmap step done R<n> <step>`; an item finished: `aerie roadmap done R<n>`.
   - What is left: a step each, `aerie roadmap step add R<n> "..."`. How you would do it, and the decisions behind it: `aerie roadmap info R<n> "..."`, naming files and functions.
   - A bug you fixed and committed: `aerie bug fix B<n> "..."`. What you learned about one still open: `aerie bug note B<n> "..."`.
   - What you noticed and did not take goes on the record as the house rules say. A fault of your own unfinished work is a step on its item, not a bug.
3. **The changelog**, where the space keeps one: `aerie help versions` says what earns a line and when.
4. **Clear up after yourself**: `aerie tidy` ends what the session left running.
5. **Reply in the order a reader needs**: what is done and proven, what is done and not proven, what is left, and anything that waits on the person. Give each failure with its output.
