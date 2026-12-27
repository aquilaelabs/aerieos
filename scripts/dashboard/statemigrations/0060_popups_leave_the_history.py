"""State 59 to 60: an account's history no longer holds what a page said
about a press.

Every pop-up a page showed ("Copied", "saved", "type the new name first")
was kept on the Notifications page beside what mattered, and pushed it off
the end. The controller writes the history itself now (troubles.py): what
broke and when it was over, asks and their answers, jobs, what was put away.
A page's own words are kept no longer, and the ones kept so far go, so the
history does not open on pages of them.

What stays: every answer to an ask, every job's end, and each line the
controller itself wrote, known by its opening, since it was filed under the
same word as a pop-up ("said"). A file that cannot be read is left as it is.
Run again it finds nothing more to take. Never edited once shipped
(stateversion.py).
"""
import json
from pathlib import Path

# The controller's own lines in every release with a notices file: the
# upgrades' (states 48 to 59), a release complete, a Console taken over.
OWN = ("Agents may: a setting for something of the space's", "The bell no longer reaches you by email", "Controller settings no longer has Mail",
       "Discord: AerieOS no longer connects", "Tailscale Funnel is no longer how", "A container is no longer given an AMD card",
       "A Mac is no longer a node", "from the copy an earlier release installed", "Debug mode and the dev features switch are gone",
       " is complete: every file it must carry is on it (", "'s Console in ")


def run(ctx):
    for f in sorted((Path(ctx["state"]) / "notices").glob("u_*.json")):
        try:
            rows = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(rows, list):
            continue
        keep = [r for r in rows if isinstance(r, dict)
                and (r.get("kind") in ("ask", "job") or any(w in str(r.get("text") or "") for w in OWN))]
        if len(keep) != len(rows):
            tmp = f.with_name(f.name + ".new")
            tmp.write_text(json.dumps(keep, indent=2), encoding="utf-8")
            tmp.replace(f)
