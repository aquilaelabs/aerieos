---
name: aerie-plan
description: Turn a request that is more than one change into a roadmap item with every step to reach it, before starting the work. Use when asked to plan, when a task will take several commits, or when work worth doing is found that is out of scope now.
---

# Planning a roadmap item

How to write one. What a roadmap item is, and when work goes on the roadmap at all, the briefing and the space's house rules say.

1. **Look before adding.** `aerie roadmap` lists what is open. More work toward a goal that is already there is a step on that item, not a new item.
2. **Write the goal as one sentence** that says what will be true when it is done, in words a person who was not in this conversation can read.
3. **Add it, then its steps.**
   - `aerie roadmap add "..."` gives the item its number.
   - `aerie roadmap step add R<n> "..."` for each piece, in the order they must land. A step is something that can be finished and checked by itself.
4. **Attach what the next reader needs**: the files, the functions, the approach chosen and why, with `aerie roadmap info R<n> [STEP] "..."`. Decisions go here; the steps say what is next.
5. **Say which release it is for** when that is known: `aerie roadmap target R<n> X.Y.Z`.
6. **Keep it true as you work.** `aerie roadmap step done R<n> <step>` as each lands, `aerie roadmap done R<n>` when the goal is met. A step on the wrong item moves with `aerie roadmap step mv`.

Do not start on a parked item: `aerie roadmap unshelve R<n> WHY` asks for it back, and nothing is read for or drafted until a person approves.

If a step needs a decision that is the person's to make, ask it before writing the steps that depend on it.
