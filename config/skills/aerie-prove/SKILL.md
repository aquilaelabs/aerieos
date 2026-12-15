---
name: aerie-prove
description: Show that a change works where a person will meet it, after its tests pass and before calling it done. Use when finishing a change to anything a person sees or runs, and when asked whether something works.
---

# Proving a change

Tests passing is not done. A change is proven when you have used it the way a person would and read the outcome itself.

1. **Name what you will look at** before you look: the screen, the file, the row or the program's own answer that shows the change worked. The absence of the old symptom is not it.
2. **Run what the space runs**: `aerie build`, `aerie test`, and `aerie run -- CMD` for anything else. Start a long one in the background and act on its result when it ends.
3. **Use it where it lives.**
   - A page of a running app: `aerie devapp` says where the space's dev instance answers; `aerie capture shot URL OUT.png` photographs a screen at rest and `aerie capture reel` shows change over time.
   - An app on the emulator: `aerie emu start`, then capture as above.
   - A command or a file: run it and read what it printed or wrote.
4. **Read the outcome, do not infer it.** Look at the picture you took. Open the file that was written.
5. **Check the neighbors**: the same pattern elsewhere, a phone width as well as a desk, the empty and the failed case.
6. **Say what you saw** in your reply: what you ran, what it showed, and anything you could not check, as not checked. A step you skipped is said as skipped.

If the proof fails, the change is not done: fix it and prove it again.
