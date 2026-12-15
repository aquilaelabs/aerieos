---
name: aerie-diagnose
description: Find the cause of a bug before changing code, and leave what was learned on the space's bug tracker. Use when something fails and the cause is not yet known, when a fix did not hold, or when asked to look into a bug by its number.
---

# Diagnosing a bug

Work in this order, and do not skip to a fix.

1. **Read the record first.** `aerie bug show B<n>` if it has a number; `aerie bug` to see whether it is already filed. A note there may already say what was ruled out.
2. **Reproduce it.** Find the shortest steps that show the failure, and run them. If it cannot be made to fail, say so and stop guessing: record how often it shows (`always`, `sometimes`, `once`).
3. **Say what you expect and what happens**, each in one sentence. If you cannot, you do not understand the bug yet.
4. **Narrow it.** Halve the distance between a state that works and one that does not: an older commit, a smaller input, one setting at a time. Change one thing between runs.
5. **Name the cause, then prove it.** State the cause as a claim that could be false, and make one run that would show it false. A fix that works for a reason you cannot state is not a fix.
6. **Fix the cause, not the symptom.** Add a test that fails without the fix and passes with it, and run it both ways.
7. **Leave it on the record.**
   - What you learned about an open bug: `aerie bug note B<n> "..."`.
   - A bug that was there before your task and is out of its scope: `aerie bug add "..." --sev low|medium|high --area "..." --repro "..." --reproduces always|sometimes|once|untried`.
   - One you fixed: `aerie bug fix B<n> "what fixed it"`.

Say plainly in your reply what the cause was, how you know, and what you ran. If you did not find the cause, say what you ruled out.
