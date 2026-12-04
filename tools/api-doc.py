#!/usr/bin/env python3
"""docs/api.md, written from server.py: every /api/ path in the
route record, its method and how it is matched, the first sentence of
its handler's docstring, and the permissions the handler refuses on. Read
with ast rather than by running the server, so a route that is added and
not described shows up as a row with no words, which aerie lint's check turns
into a failure by holding the page equal to this output. --check compares
and says what differs."""
import ast
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
import routegates  # noqa: E402
SRC = ROOT / "scripts" / "dashboard" / "server.py"
OUT = ROOT / "docs" / "api.md"


def routes(tree, method):
    """A method's routes in the order they are matched, off the route record
    (ROUTES): each Route's first four fields, and none of the doors, which
    are answered ahead of the routes."""
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "ROUTES" for t in node.targets):
            for el in node.value.elts:
                did, how, path, fn = (ast.literal_eval(e) for e in el.args[:4])
                if did == method and how != "door":
                    yield how, path, fn


def handlers(tree):
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "Handler":
            for fn in node.body:
                if isinstance(fn, ast.FunctionDef):
                    out[fn.name] = fn
    return out


def first_sentence(fn):
    doc = ast.get_docstring(fn) or ""
    doc = " ".join(doc.split())
    m = re.match(r"(.{0,220}?[.!?])(\s|$)", doc)
    return m.group(1) if m else doc[:220]


CENTRAL = {"owner": "the owner's alone, held by the dispatcher", "admin": "an administrator's, held by the dispatcher",
           "person": "a person's own sign-in, never a session's token, held by the dispatcher"}


def asked(gate, asks=()):
    """A route's gate as the page says it: what the dispatcher holds, with
    what the handler asks of that person besides, or the names of what the
    handler asks (scripts/lib/routegates.py)."""
    if not gate:
        return ""
    if gate[0] == "handler":
        return ", ".join(f"`{n}`" for n in gate[1:])
    return CENTRAL.get(gate[0], gate[0]) + ("; then " + ", ".join(f"`{n}`" for n in asks) if asks else "")


# Who calls a route, read off the code that names its path: each caller's
# own sources, never a list kept by hand. A path is named where it stands
# whole, so /api/git is not found in /api/gitignore.
CALLERS = (
    ("the page", ("scripts/dashboard/*.js", "scripts/dashboard/*.html")),
    ("a session's command", ("scripts/aerie", "scripts/lib/*.py", "scripts/lib/*.sh", "scripts/dashboard/bb-*", "nodes/bb-*",
                             "scripts/agent/aerieos_agent/*.py")),
    ("the editor", ("apps/vscode/*.js", "apps/vscode/lib/*.js")),
    ("the Windows companion", ("apps/windows/bbcompanion/*.py",)),
)
SAID = {"page": "the page", "session": "a session's command", "android": "the phone app", "editor": "the editor",
        "companion": "the Windows companion", "public": "a person's own script"}
ORDER = ("the page", "a session's command", "the phone app", "the editor", "the Windows companion", "a person's own script")


def sources():
    """{caller: the text of everything it is written in}, and the paths the
    phone app's contract pins."""
    import json
    text = {}
    for who, globs in CALLERS:
        text[who] = "\n".join(f.read_text(encoding="utf-8", errors="replace") for g in globs for f in sorted(ROOT.glob(g)) if f.is_file())
    try:
        app = json.loads((ROOT / "apps" / "android" / "api-surface.json").read_text(encoding="utf-8")).get("endpoints") or []
    except (OSError, ValueError):
        app = []
    return text, {str(e.get("path") or "").split("?")[0] for e in app if isinstance(e, dict)}


def callers_of(path, how, said, text, app):
    """Who calls the route at `path`, in the page's order: each caller whose
    sources name the path, the phone app where its contract pins it (or a
    path under it, for a prefix route), and whoever the route itself says
    (`said`, its callers field)."""
    found = {who for who, body in text.items() if re.search(re.escape(path) + r"(?![A-Za-z0-9_-])", body)}
    if any(p == path or (how == "prefix" and p.startswith(path)) for p in app):
        found.add("the phone app")
    found |= {SAID.get(w, w) for w in said}
    return [w for w in ORDER if w in found] + sorted(found - set(ORDER))


def render():
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    fns = handlers(tree)
    gates, more, said = {}, {}, {}
    for m, _h, p, _f, g, el in routegates.routes_of(tree):
        gates[(m, p)] = ast.literal_eval(g) if g is not None else None
        more[(m, p)] = next((ast.literal_eval(k.value) for k in el.keywords if k.arg == "asks"), ())
        said[(m, p)] = next((ast.literal_eval(k.value) for k in el.keywords if k.arg == "callers"), ())
    text, app = sources()
    lines = ["# The dashboard's API", "",
             "Written from `scripts/dashboard/server.py` by `tools/api-doc.py`; `aerie lint` holds this page equal to it.",
             "Every request carries the account's credential (a session's token, or the person's cookie or",
             "basic auth). The last column is the route's gate in the route record: what the dispatcher holds",
             "before the handler runs (and after `then`, what the handler asks of that person besides), or the",
             "names of everything the handler itself asks: a permission (of the",
             "install, or of the space the request names), `space` for a space the account sees, `unlocked` for",
             "one not locked against it, `space-owner` for the space's own owner, `node:` and `instance:` for a",
             "permission asked of one node or one",
             "cluster, `dial:` for a session's ask under the space's Agents may, `own` for the account's own",
             "things, and `seen` or `open` where the handler refuses nobody signed in (`seen`: the answer holds",
             "what the asker may see). A name is everything the handler consults, so a permission read only to",
             "draw a dead button is named too. A `prefix` route takes every path it prefixes, in the order",
             "listed; an `exact` one takes its path alone. The companion app's own contract is",
             "`apps/android/api-surface.json`.",
             "",
             "Called by says who each route is for, read off the code that names its path: the page's own",
             "scripts, the `aerie` command a session runs, the phone app's contract, the editor and the Windows",
             "companion. A route none of them names says who it is for in the route record, and one that is",
             "nobody's fails `aerie lint`. A route only the page calls may change with the page, in the same",
             "release; one a session's command or an app calls is read by a copy that may be a release behind,",
             "so it only ever gains fields ([compatibility.md](compatibility.md)).", "",
             "| Method | Path | Match | Handler | What it does | Asks | Called by |", "|---|---|---|---|---|---|---|"]
    for method in ("GET", "POST"):
        for how, path, fn in routes(tree, method):
            f = fns.get(fn)
            words = first_sentence(f) if f else "(no handler by that name)"
            who = callers_of(path, how, said.get((method, path), ()), text, app)
            lines.append(f"| {method} | `{path}` | {how} | `{fn}` | {words.replace('|', '\\\\|')} | {asked(gates.get((method, path)), more.get((method, path), ()))} "
                         f"| {', '.join(who) or NOBODY} |")
    return "\n".join(lines) + "\n"


# What a route nobody was found to call says in its row, and what --check
# fails on.
NOBODY = "nobody"


if __name__ == "__main__":
    text = render()
    if "--check" in sys.argv:
        have = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        orphans = [ln.split("|")[2].strip() for ln in text.splitlines() if ln.rstrip().endswith(f"| {NOBODY} |")]
        if orphans:
            print(f"  [FAIL] {len(orphans)} route(s) are nobody's: {', '.join(orphans[:8])}. Nothing of AerieOS's own names the path, so the "
                  "route says who it is for in the route record (callers=...), or it goes")
            sys.exit(1)
        if have == text:
            print(f"  [ok]   docs/api.md is server.py's {sum(1 for ln in text.splitlines() if ln.startswith(('| GET |', '| POST |')))} routes, word for word")
            sys.exit(0)
        print("  [FAIL] docs/api.md differs from server.py's routes: tools/api-doc.py rewrites it")
        sys.exit(1)
    if "--print" in sys.argv:
        sys.stdout.write(text)
    else:
        OUT.write_text(text, encoding="utf-8")
        print(f"docs/api.md: {sum(1 for ln in text.splitlines() if ln.startswith(('| GET |', '| POST |')))} routes")
