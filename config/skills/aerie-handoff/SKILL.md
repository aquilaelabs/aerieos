---
name: aerie-handoff
description: Leave a piece of work so that the next session, or a person, can pick it up without this conversation. Use when stopping with work unfinished, when a task or a batch of them is done, and when asked to hand over or wrap up.
---

# Handing work on

The next reader has the repository and the space's notebook, and nothing of this conversation.

1. **Commit what is whole.** Work in progress that is not committed is said in your reply with its files, never left silent.
2. **Put the state on the record, not only in your reply.**
   - Steps finished: `aerie roadmap step done R<n> <step>`; an item finished: `aerie roadmap done R<n>`.
   - What is left and how you would do it: `aerie roadmap info R<n> "..."`, naming files and functions.
   - A bug you fixed: `aerie bug fix B<n> "..."`. What you learned about one still open: `aerie bug note B<n> "..."`.
   - A bug or work you noticed and did not take: `aerie bug add` or `aerie roadmap add`.
3. **Say what a person meets**: `aerie changelog add "..." --cat NAME` for a change that reaches whoever uses the space's product.
4. **Clear up after yourself**: `aerie tidy` ends what the session left running.
5. **Reply in the order a reader needs**: what is done and proven, what is done and not proven, what is left, and anything that waits on the person. Give each failure with its output.

Never report a success you did not see.
