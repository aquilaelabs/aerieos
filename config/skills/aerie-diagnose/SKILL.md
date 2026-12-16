---
name: aerie-diagnose
description: Find the cause of a bug before changing code, and leave what was learned on the space's bug tracker. Use when something fails and the cause is not yet known, when a fix did not hold, or when asked to look into a bug by its number.
---

# Diagnosing a bug

This is a method. Whether a bug is yours to fix now, and what gets filed, is what the space's house rules say: read them first where they speak of bugs, and follow them over anything here.

1. **Read the record.** `aerie bug show B<n>` if it has a number; `aerie bug find WORDS` to see whether it is already filed. A note there may already say what was ruled out.
2. **Decide whose it is.** A fault of your own unfinished work is fixed as part of that work. One that was there before your task and is outside it is filed with how to reproduce it and left, unless the house rules have you fix it.
3. **Reproduce it.** Find the shortest steps that show the failure, and run them. If it cannot be made to fail, say so and stop guessing: record how often it shows (`always`, `sometimes`, `once`).
4. **Say what you expect and what happens**, each in one sentence. If you cannot, you do not understand the bug yet.
5. **Narrow it.** Halve the distance between a state that works and one that does not: an older commit, a smaller input, one setting at a time. Change one thing between runs.
6. **Name the cause, then prove it.** State the cause as a claim that could be false, and make one run that would show it false. A fix that works for a reason you cannot state is not a fix.
7. **Fix the cause, not the symptom**, with a test that fails without the fix and passes with it, run both ways.
8. **Leave it on the record**, with the tracker's own verbs:
   - What you learned about an open bug: `aerie bug note B<n> "..."`.
   - One to file: `aerie bug add "..." --sev low|medium|high|critical --area "..." --repro "..." --reproduces always|sometimes|once|untried`.
   - One you fixed: `aerie bug fix B<n> "what fixed it"`, after the fix is committed. One that had no number is filed first, then closed.

Say plainly in your reply what the cause was, how you know, and what you ran. If you did not find the cause, say what you ruled out.
