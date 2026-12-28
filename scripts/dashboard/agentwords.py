"""What a coding agent's adapter says of how it is launched, in words, and
those words held to their shape.

An agent's adapter is data: the `agent` of its pack's manifest, every
pack's in the same words, and one writer turns them into a session's
launcher (bb-agent-hook launch_lines, which bb-tty calls). This module is
the one place those words are checked (toolpacks.py asks it for every
manifest, and unit/test_agentwords.py holds the test's agent packs to it), so
no two agents drift into two dialects.

A word lands in a line a shell reads, in a program's arguments or in a path
under the account's home, so each is held to plain characters here and is
quoted again where it is written: nothing a manifest says is ever a line of
shell. What only AerieOS's own entries may say (`official`: the caller's
word, from the signed index or the shipped table, never the manifest's) is
what names a part of AerieOS itself: its own script that answers a hooks'
trust, the space's own model setting, the folder its conversations are
copied to.

    launch     base, model_args, model_env, effort_args, env, env_from, own_server,
               hook_trust, briefing, respawn, first_prompt, signed_in,
               resume, trust, more_dirs, view
    beside it  efforts, model_from, state_from, title, asking, pasted, log, page, mcp, plugins
    its hooks  home_env, home, keep, log, matchers (hooks_place)

Unknown keys are refused by name: a word this build does not know is a word
of a later format, and reading half an adapter would start an agent wrong.
"""
import re

import packformat

# A plain word of a command line, and an option.
ARG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._=:,/-]{0,80}$|^-{1,2}[A-Za-z0-9][A-Za-z0-9._=:,/-]{0,80}$")
FLAG = re.compile(r"^-{1,2}[A-Za-z0-9][A-Za-z0-9-]{0,40}$")
# A path under a folder, never out of it.
REL = re.compile(r"^(?!/)(?!.*(?:^|/)\.\.?(?:/|$))[A-Za-z0-9._/-]{1,200}$")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,59}$")
ENV = re.compile(r"^[A-Z][A-Z0-9_]{0,40}$")
KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,60}$")
# A word that carries one placeholder: letters, the quotes an option's value
# may need, and the placeholder itself. Never a character a shell acts on
# inside double quotes ($, a backquote, a backslash).
TEMPLATE = re.compile(r'^[A-Za-z0-9=._/:,"-]{0,60}\{[a-z]+\}[A-Za-z0-9=._/:,"-]{0,60}$')
# One assignment of a TOML table, the line that says a folder is trusted.
TOML_LINE = re.compile(r'^[A-Za-z_][A-Za-z0-9_-]{0,40} = (?:"[A-Za-z0-9_. -]{0,40}"|true|false|[0-9]{1,9})$')
# A file's name with the wildcards a search takes, {id} for the conversation.
GLOB = re.compile(r"^(?!/)(?!.*(?:^|/)\.\.?(?:/|$))[A-Za-z0-9._/*{}-]{1,200}$")
FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,60}$")
SAYS = re.compile(r"^[^\n\r\x00-\x1f]{1,80}$")

BRIEFING = ("none", "flag-file", "flag-text", "arg-json", "dir-env", "env-file", "hook", "config")
FIRST = ("after-dashdash", "flag", "none")
MODEL_FROM = ("list", "router", "space")
STATE_FROM = ("hooks", "title")
LOGS = ("messages", "rollout", "events", "acp", "export", "steps")
# The keys of agent.launch and of each object in it are the format's
# (packformat.KEYS), which _only holds each to.
# A folder's name under /tmp, {uid} where the account's number goes.
VIEW_TMP = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
# What an env_from value may stand a part of this start in for.
ENV_FROM = ("{router_key}", "{dir}", "{tdir}", "{id}")


def _note(k):
    """Whether a key is a note for whoever reads the file, which nothing
    reads."""
    return isinstance(k, str) and k.startswith("//")


# The words a title or an input box shows, as a manifest says them: one
# line of printable words, no markup.
TITLE_WORDS = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .,:;'()#/&-]{0,39}$|^\[[A-Za-z0-9 .,:;'()#/&-]{1,39}$")


def _marks(v):
    """Whether a title's marks are said as a manifest says them: up to 8
    single characters, none a letter, a digit, a space or markup."""
    return isinstance(v, list) and 1 <= len(v) <= 8 and all(isinstance(x, str) and len(x) == 1 and x.isprintable() and not x.isalnum()
                                                            and not x.isspace() and x not in "<>{}\\\"'`$" for x in v)


def _only(d, what, errors):
    """A dict's keys held to the ones this build reads, the format's keys of
    the object at `what` (packformat.keys_of); False (with the reason said)
    for anything else."""
    keys = packformat.keys_of(what)
    if not isinstance(d, dict):
        errors.append(f"{what} is an object")
        return False
    more = sorted(k for k in d if k not in keys and not _note(k))
    if more:
        errors.append(f"{what} says {', '.join(map(str, more))}, which this AerieOS does not read: {what} holds {', '.join(keys)}")
        return False
    return True


def _words(v, what, errors, most=8, placeholders=(), pattern=ARG):
    """A list of plain words, any of which may be one of the placeholders
    whole or carry one; [] with the reason said when it is not one."""
    ok = isinstance(v, list) and 1 <= len(v) <= most
    for w in v if ok else []:
        if not isinstance(w, str):
            ok = False
        elif w in placeholders or pattern.fullmatch(w):
            continue
        elif TEMPLATE.fullmatch(w) and re.search(r"\{[a-z]+\}", w).group(0) in placeholders:
            continue
        else:
            ok = False
    if not ok:
        errors.append(f"{what} lists up to {most} plain words" + (f", {' or '.join(placeholders)} where that goes" if placeholders else ""))
        return []
    return list(v)


def _env_names(v, what, errors):
    if not (isinstance(v, list) and 1 <= len(v) <= 6 and all(isinstance(k, str) and ENV.fullmatch(k) for k in v)):
        errors.append(f"{what} lists up to 6 variables' names")
        return []
    return list(v)


def _briefing(b, errors, official):
    what = "agent.launch.briefing"
    if not _only(b, what, errors):
        return None
    how = b.get("how")
    if how not in BRIEFING or (how == "config" and not official):
        errors.append(f"{what}.how is one of {', '.join(x for x in BRIEFING if x != 'config')}")
        return None
    out: dict = {"how": how}
    if how in ("flag-file", "flag-text"):
        if not (isinstance(b.get("flag"), str) and FLAG.fullmatch(b["flag"])):
            errors.append(f"{what}.flag is the option {how} hands the briefing with, e.g. --rules")
            return None
        out["flag"] = b["flag"]
    elif how == "arg-json":
        args = _words(b.get("args"), f"{what}.args", errors, most=4, placeholders=("{json}",))
        if not args or sum("{json}" in w for w in args) != 1:
            errors.append(f"{what}.args are the words the briefing goes after, one of them carrying {{json}} where its text goes as a JSON string")
            return None
        out["args"] = args
    elif how in ("dir-env", "env-file"):
        if not (isinstance(b.get("env"), str) and packformat.env_name_ok(b["env"])):
            errors.append(f"{what}.env is a variable of the agent's own that names the briefing's " + ("folder" if how == "dir-env" else "file"))
            return None
        out["env"] = b["env"]
        if how == "dir-env":
            if not (isinstance(b.get("file"), str) and FILE.fullmatch(b["file"])):
                errors.append(f"{what}.file is the name the agent reads its instructions under in that folder, e.g. AGENTS.md")
                return None
            out["file"] = b["file"]
    return out


def _respawn(r, errors):
    what = "agent.launch.respawn"
    if isinstance(r, list):
        return _words(r, what, errors, most=6) if r else []
    if not _only(r, what, errors):
        return None
    if not (isinstance(r.get("newest"), str) and re.fullmatch(r"[a-z0-9-]{0,16}", r["newest"])) \
            or not (isinstance(r.get("flag"), str) and FLAG.fullmatch(r["flag"])):
        errors.append(f"{what} is the words a respawn goes on with, or newest (the folder its conversations are kept in under the tree's, \"\" for the tree's own) "
                      "and flag (the option its newest conversation's id goes after)")
        return None
    out = {"newest": r["newest"], "flag": r["flag"]}
    if r.get("else") is not None:
        other = _words(r["else"], f"{what}.else", errors, most=6)
        if not other:
            return None
        out["else"] = other
    return out


def _signed_in(c, command, errors):
    what = "agent.launch.signed_in"
    if not _only(c, what, errors):
        return None
    out = {}
    if c.get("status") is not None:
        status = _words(c["status"], f"{what}.status", errors, most=6)
        if not status or status[0] != command:
            errors.append(f"{what}.status runs the agent's own command, e.g. [\"{command or 'foo'}\", \"auth\", \"status\"]")
            return None
        out["status"] = status
        said = [k for k in ("out_squeezed", "out_starts") if c.get(k) is not None]
        if len(said) != 1 or not (isinstance(c[said[0]], str) and SAYS.fullmatch(c[said[0]])):
            errors.append(f"{what} says how its status reads signed out: out_squeezed (words in its answer with the spaces out) or out_starts (how a line of it starts)")
            return None
        out[said[0]] = c[said[0]]
        for k, ok in (("here", lambda v: isinstance(v, bool)), ("plan", lambda v: isinstance(v, str) and KEY.fullmatch(v))):
            if c.get(k) is not None:
                if not ok(c[k]):
                    errors.append(f"{what}.{k} is " + ("true or false" if k == "here" else "the field of its status's answer that says the plan"))
                    return None
                out[k] = c[k]
        return out
    if c.get("env") is not None:
        out["env"] = _env_names(c["env"], f"{what}.env", errors)
        if not out["env"]:
            return None
    if c.get("file") is not None:
        if not (isinstance(c["file"], str) and REL.fullmatch(c["file"])):
            errors.append(f"{what}.file is where its sign-in is kept, under its own home")
            return None
        out["file"] = c["file"]
        if c.get("field") is not None:
            if not (isinstance(c["field"], list) and 1 <= len(c["field"]) <= 6 and all(isinstance(k, str) and KEY.fullmatch(k) for k in c["field"])):
                errors.append(f"{what}.field is the keys down to what in that file says who is signed in")
                return None
            out["field"] = list(c["field"])
        if c.get("comments") is not None:
            out["comments"] = bool(c["comments"])
    if not out:
        errors.append(f"{what} says how it is known an account is signed in: status (its own verb), or env and file")
        return None
    return out


def _resume(r, errors, official):
    what = "agent.launch.resume"
    if not _only(r, what, errors):
        return None
    # {tree} is the session's tree (framework 7.8): a program that asks which
    # directory a conversation recorded elsewhere goes on in is told.
    args = _words(r.get("args"), f"{what}.args", errors, most=4, placeholders=("{id}", "{tree}"))
    if not args or sum("{id}" in w for w in args) != 1 or sum("{tree}" in w for w in args) > 1:
        errors.append(f"{what}.args are the words that resume a conversation, {{id}} where its id goes and {{tree}} where the session's tree may")
        return None
    out = {"args": args}
    # A program that goes on with a conversation only in the tree it was
    # recorded in, whatever directory it is started in (framework 7.9): it
    # is resumed in that tree's session and in no other.
    if r.get("same_tree") is not None:
        if r["same_tree"] is not True:
            errors.append(f"{what}.same_tree is true, for a program that goes on with a conversation only in the tree it was recorded in, or is left out")
            return None
        out["same_tree"] = True
    st = r.get("store")
    if st is None:
        return out
    if not _only(st, f"{what}.store", errors):
        return None
    ways = [k for k in ("own", "at", "find", "has") if st.get(k) is not None]
    if len(ways) != 1 or (ways[0] == "own" and not (official and st["own"] is True)):
        errors.append(f"{what}.store says one way its log is put back where its program looks: at (a path under its home), find (a folder searched) or has (asked of its own program)")
        return None
    way, store = ways[0], {}
    if way == "own":
        store = {"own": True}
    elif way == "at":
        if not (isinstance(st["at"], str) and GLOB.fullmatch(st["at"]) and "*" not in st["at"] and "{id}" in st["at"]):
            errors.append(f"{what}.store.at is the log's path under the agent's home, {{id}} for the conversation")
            return None
        store = {"at": st["at"]}
    elif way == "find":
        seek = [k for k in ("name", "path") if st.get(k) is not None]
        if not (isinstance(st["find"], str) and REL.fullmatch(st["find"])) or len(seek) != 1 \
                or not (isinstance(st[seek[0]], str) and GLOB.fullmatch(st[seek[0]]) and "{id}" in st[seek[0]]):
            errors.append(f"{what}.store.find is the folder under its home that is searched, with name (a file's name) or path (its path under that folder), {{id}} in it")
            return None
        store = {"find": st["find"], seek[0]: st[seek[0]]}
        if st.get("only_here") is not None:
            store["only_here"] = bool(st["only_here"])
        if st.get("put") is not None:
            if not (isinstance(st["put"], str) and GLOB.fullmatch(st["put"]) and "*" not in st["put"] and "{id}" in st["put"]):
                errors.append(f"{what}.store.put is where the log is put when it is not found, under its home: {{id}}, {{date}} and {{stamp}} are filled")
                return None
            store["put"] = st["put"]
        elif not store.get("only_here"):
            errors.append(f"{what}.store says put (where the log goes when it is not found) or only_here (it resumes only where it ran)")
            return None
    else:
        has = _words(st["has"], f"{what}.store.has", errors, most=4, placeholders=("{id}",))
        bring = _words(st.get("bring"), f"{what}.store.bring", errors, most=4, placeholders=("{file}",))
        if not has or not bring:
            return None
        store = {"has": has, "bring": bring}
    out["store"] = store
    return out


def _trust(t, errors, official):
    what = "agent.launch.trust"
    if not _only(t, what, errors):
        return None
    how = t.get("how")
    if how == "own" and official:
        return {"how": "own"}
    if how not in ("toml-table", "json-list") or not (isinstance(t.get("file"), str) and REL.fullmatch(t["file"])):
        errors.append(f"{what} says how its trust-this-folder question is answered: toml-table or json-list, in a file under its own home")
        return None
    out = {"how": how, "file": t["file"]}
    if how == "toml-table":
        if not (isinstance(t.get("table"), str) and KEY.fullmatch(t["table"])) or not (isinstance(t.get("line"), str) and TOML_LINE.fullmatch(t["line"])):
            errors.append(f"{what} names the table the folder is a table of and the one line that says it is trusted, e.g. trust_level = \"trusted\"")
            return None
        out.update(table=t["table"], line=t["line"])
    else:
        if not (isinstance(t.get("key"), str) and KEY.fullmatch(t["key"])):
            errors.append(f"{what}.key is the list of trusted folders in that file")
            return None
        out["key"] = t["key"]
        if t.get("comments") is not None:
            out["comments"] = bool(t["comments"])
    return out


def _hook_trust(t, errors):
    what = "agent.launch.hook_trust"
    if not _only(t, what, errors):
        return None
    if not (isinstance(t.get("script"), str) and FILE.fullmatch(t["script"]) and isinstance(t.get("home_env"), str) and ENV.fullmatch(t["home_env"])
            and isinstance(t.get("home"), str) and REL.fullmatch(t["home"]) and isinstance(t.get("arg"), str) and FLAG.fullmatch(t["arg"])
            and isinstance(t.get("bypass"), str) and FLAG.fullmatch(t["bypass"])):
        errors.append(f"{what} names AerieOS's own script that answers its hooks' trust, its home, and the two options")
        return None
    return {k: t[k] for k in ("script", "home_env", "home", "arg", "bypass")}


def _view(v, errors):
    """What an agent keeps that a session's view has to give it a place
    for: `tmp`, a folder under /tmp it keeps between the turns of one
    conversation, which a session started again has to find where it was;
    and `own`, a folder under the account's home it names files in by its
    process's number, which each view (a pid namespace of its own) has to
    have for itself."""
    what = "agent.launch.view"
    if not _only(v, what, errors):
        return None
    out = {}
    if v.get("tmp") is not None:
        t = v["tmp"]
        if not (isinstance(t, str) and t.count("{uid}") <= 1 and VIEW_TMP.fullmatch(t.replace("{uid}", "0"))):
            errors.append(f"{what}.tmp is the name of a folder of its own under /tmp, {{uid}} where the account's number goes: tool-{{uid}}")
            return None
        out["tmp"] = t
    if v.get("own") is not None:
        o = v["own"]
        if not (isinstance(o, str) and REL.fullmatch(o) and "/" in o):
            errors.append(f"{what}.own is a folder inside the agent's own folder under the account's home, e.g. .tool/sessions")
            return None
        out["own"] = o
    if not out:
        errors.append(f"{what} says tmp, own or both")
        return None
    return out


# A setting of the agent's own, by name, and a plain value of one.
SETTING = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,60}$")


def _elsewhere(v, errors):
    """What a session of a space of several repositories starts with, for a
    program that is given its own tree alone and has a setting that lets it
    work past it: the option its settings go after and the settings, a JSON
    object of plain values the launcher writes on its command line. Beside
    `launch` and not in it: a release from before the word passes it over
    there, where it refuses a launch it cannot read whole."""
    flag, js = (v.get("flag"), v.get("json")) if isinstance(v, dict) and set(v) <= {"flag", "json"} else (None, None)
    ok = isinstance(flag, str) and flag.startswith("-") and ARG.fullmatch(flag) and isinstance(js, dict) and 1 <= len(js) <= 8
    ok = ok and all(isinstance(k, str) and SETTING.fullmatch(k) and (isinstance(x, (bool, int)) or isinstance(x, str) and ARG.fullmatch(x))
                    for k, x in js.items())
    if not ok:
        errors.append('agent.elsewhere is the option its own settings go after and up to 8 of them by name, each true, false, '
                      'a number or a plain word: {"flag": "--settings", "json": {"allowOutside": true}}')
        return None
    return {"flag": flag, "json": dict(js)}


def _asking(v, errors):
    """How it is known that a program waits on its person's answer where no
    hook of its says so: the marks its title starts with while it does. A
    word of its own beside `title` and not in it: a release from before the
    word passes it over there, where it refuses a title it cannot read
    whole."""
    if not (isinstance(v, dict) and set(k for k in v if not _note(k)) == {"title"} and _marks(v["title"])):
        errors.append('agent.asking says the marks its program sets at the head of its pane\'s title while it waits for an answer, '
                      'up to 8 single characters: {"title": ["?"]}')
        return None
    return {"title": list(v["title"])}


def launch_checked(raw, command, errors, official=False, model_from="list"):
    """An adapter's `launch` held to its shape and cut down to what the
    launcher's writer reads, or None with the reasons added to `errors`.
    `command` is the agent's own program, which a status verb runs."""
    if not _only(raw, "agent.launch", errors):
        return None
    bad = len(errors)
    out: dict = {}
    if raw.get("base") is not None:
        out["base"] = _words(raw["base"], "agent.launch.base", errors, most=12, placeholders=("{project}",))
    for k, hole in (("model_args", "{model}"), ("effort_args", "{effort}")):
        if raw.get(k) is not None:
            got = _words(raw[k], f"agent.launch.{k}", errors, most=4, placeholders=(hole,))
            if got and sum(hole in w for w in got) != 1:
                errors.append(f"agent.launch.{k} carries {hole} once, where the pick goes")
            out[k] = got
    if raw.get("model_env") is not None:
        # For a program whose model is picked in its config rather than on
        # its command line: a variable of its own, its value a template with
        # {model} once where the pick goes (JSON's quotes and braces allowed,
        # never a character a shell acts on inside double quotes).
        me = raw["model_env"]
        if not (isinstance(me, dict) and len(me) == 1 and all(
                isinstance(k, str) and ENV.fullmatch(k) and packformat.env_name_ok(k) and isinstance(v, str)
                and v.count("{model}") == 1 and re.fullmatch(r'[A-Za-z0-9._/:,"{} -]{1,120}', v) and not re.search(r"\{(?!model\})[a-z_]*\}", v)
                for k, v in me.items())):
            errors.append('agent.launch.model_env is the one variable of its own a picked model is handed over in, {model} once where the pick goes: '
                          '{"TOOL_CONFIG": "{\\"model\\":\\"router/{model}\\"}"}')
        else:
            out["model_env"] = dict(me)
    if raw.get("env") is not None:
        env = raw["env"]
        if not (isinstance(env, dict) and len(env) <= 8 and all(isinstance(k, str) and ENV.fullmatch(k) and packformat.env_name_ok(k)
                                                                and isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9._:,-]{0,80}", v) for k, v in env.items())):
            errors.append("agent.launch.env maps up to 8 variables of the agent's own to plain words (an updater off, a telemetry switch), never a path or a secret")
        else:
            out["env"] = dict(env)
    if raw.get("env_from") is not None:
        ef = raw["env_from"]
        ok = isinstance(ef, dict) and 1 <= len(ef) <= 6
        for k, v in ef.items() if ok else []:
            holes = re.findall(r"\{[a-z_]+\}", v) if isinstance(v, str) else None
            if not (isinstance(k, str) and ENV.fullmatch(k) and (official or packformat.env_name_ok(k)) and holes
                    and all(h in ENV_FROM for h in holes) and re.fullmatch(r"[A-Za-z0-9._/{}-]{1,120}", v) and ".." not in v
                    and ("{router_key}" not in holes or model_from == "router")):
                ok = False
        if not ok:
            errors.append(f"agent.launch.env_from maps up to 6 variables of the agent's own to what this start fills: {', '.join(ENV_FROM)} "
                          "(the router's key for an agent whose models are the space's router's)")
        else:
            out["env_from"] = dict(ef)
    if raw.get("own_server") is not None:
        if not (isinstance(raw["own_server"], str) and FLAG.fullmatch(raw["own_server"])):
            errors.append("agent.launch.own_server is the option that keeps it from a background server shared between sessions, where its --help lists it")
        else:
            out["own_server"] = raw["own_server"]
    if raw.get("hook_trust") is not None:
        if not official:
            errors.append("agent.launch.hook_trust (AerieOS's own script that answers a hooks' trust) is an AerieOS entry's alone")
        else:
            out["hook_trust"] = _hook_trust(raw["hook_trust"], errors)
    for k, fn in (("briefing", lambda v: _briefing(v, errors, official)), ("respawn", lambda v: _respawn(v, errors)),
                  ("signed_in", lambda v: _signed_in(v, command, errors)), ("resume", lambda v: _resume(v, errors, official)),
                  ("trust", lambda v: _trust(v, errors, official)), ("view", lambda v: _view(v, errors))):
        if raw.get(k) is not None:
            out[k] = fn(raw[k])
    if raw.get("first_prompt") is not None:
        fp = raw["first_prompt"]
        if not _only(fp, "agent.launch.first_prompt", errors) or fp.get("how") not in FIRST \
                or (fp.get("how") == "flag" and not (isinstance(fp.get("flag"), str) and FLAG.fullmatch(fp["flag"]))):
            errors.append(f"agent.launch.first_prompt.how is one of {', '.join(FIRST)}, with flag (the option a first prompt goes after) for flag")
        else:
            out["first_prompt"] = {"how": fp["how"], **({"flag": fp["flag"]} if fp["how"] == "flag" else {})}
    if raw.get("more_dirs") is not None:
        md = raw["more_dirs"]
        if not (isinstance(md, list) and len(md) == 2 and isinstance(md[0], str) and FLAG.fullmatch(md[0]) and md[1] == "{dir}"):
            errors.append('agent.launch.more_dirs is the option another folder to work in goes after, and {dir}: ["--add-dir", "{dir}"]')
        else:
            out["more_dirs"] = list(md)
    return out if len(errors) == bad else None


# The folder an agent reads skills from: a path of two or more plain parts
# under the home, as the root helper that binds into it holds it too
# (bb-session VIEW_OWN).
SKILLS_DIR = re.compile(r"\.?[A-Za-z0-9_-]{1,40}(/[A-Za-z0-9._-]{1,60}){1,5}")
# ...and the one such folder that is no agent's own: where agents that
# share skills read them.
SKILLS_SHARED = ".agents/skills"


def beside_checked(a, errors, official=False):
    """What an adapter says beside its launch, checked: the efforts Start
    offers, where its models are read, where its state is read, the shape
    of its log, what its page says of it, and where it keeps an account's
    MCP servers and plugins. {} with nothing said; None with the reasons."""
    bad, out = len(errors), {}
    if a.get("efforts") is not None:
        ef = a["efforts"]
        if not (isinstance(ef, list) and len(ef) <= 8 and all(isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,24}", x) for x in ef)):
            errors.append("agent.efforts lists up to 8 reasoning efforts Start offers")
        else:
            out["efforts"] = list(ef)
    if a.get("model_from") is not None:
        if a["model_from"] not in MODEL_FROM or (a["model_from"] == "space" and not official):
            errors.append("agent.model_from is list (its own models) or router (the space's model router's)")
        else:
            out["model_from"] = a["model_from"]
    if a.get("state_from") is not None:
        if a["state_from"] not in STATE_FROM:
            errors.append(f"agent.state_from is one of {', '.join(STATE_FROM)}")
        else:
            out["state_from"] = a["state_from"]
    if a.get("title") is not None:
        t = a["title"]
        ok = _only(t, "agent.title", errors) and _marks(t.get("working")) \
            and (t.get("waiting") is None or _marks(t["waiting"])) and (t.get("fresh") is None or (isinstance(t["fresh"], str) and bool(TITLE_WORDS.fullmatch(t["fresh"]))))
        if not ok:
            errors.append("agent.title says the marks its program sets at the head of its pane's title: working (up to 8 single "
                          "characters, each a frame of its working mark), and optionally waiting (the same, for its waiting mark) "
                          "and fresh (the words its title says before it has a task, which are no task)")
        else:
            out["title"] = {k: (list(t[k]) if k != "fresh" else t[k]) for k in ("working", "waiting", "fresh") if t.get(k) is not None}
    if a.get("asking") is not None:
        got = _asking(a["asking"], errors)
        if got:
            out["asking"] = got
    if a.get("pasted") is not None:
        if not (isinstance(a["pasted"], str) and TITLE_WORDS.fullmatch(a["pasted"])):
            errors.append("agent.pasted is how its input box starts the placeholder it shows for a long line typed into it, e.g. [Pasted text")
        else:
            out["pasted"] = a["pasted"]
    if a.get("log") is not None:
        if a["log"] not in LOGS:
            errors.append(f"agent.log is the shape of the conversation log its program writes, one of {', '.join(LOGS)}")
        else:
            out["log"] = a["log"]
    if a.get("page") is not None:
        pg = a["page"]
        if not _only(pg, "agent.page", errors) \
                or not all(isinstance(pg.get(k, ""), str) and len(pg.get(k, "")) <= 400 and "\n" not in pg.get(k, "") for k in ("guards", "extras")) \
                or not isinstance(pg.get("plugins", False), bool):
            errors.append("agent.page says in a sentence which of AerieOS's guards hold for it (guards) and where its own extras are changed (extras)")
        else:
            out["page"] = {k: pg[k] for k in ("guards", "plugins", "extras") if pg.get(k) not in (None, "", False)}
    if a.get("mcp") is not None:
        m = a["mcp"]
        how = [k for k in ("key", "table") if isinstance(m, dict) and m.get(k) is not None]
        if not _only(m, "agent.mcp", errors) or not (isinstance(m.get("file"), str) and REL.fullmatch(m["file"])) \
                or len(how) != 1 or not (isinstance(m[how[0]], str) and KEY.fullmatch(m[how[0]])):
            errors.append("agent.mcp is where it keeps an account's MCP servers, under the account's home: file, and key (a JSON file's) or table (a TOML file's)")
        else:
            out["mcp"] = {"file": m["file"], how[0]: m[how[0]]}
    if a.get("plugins") is not None:
        p = a["plugins"]
        en = p.get("enabled") if isinstance(p, dict) else None
        if not _only(p, "agent.plugins", errors) or not (isinstance(p.get("installed"), str) and REL.fullmatch(p["installed"])) \
                or (en is not None and not (isinstance(en, dict) and set(en) <= set(packformat.keys_of("agent.plugins.enabled")) and isinstance(en.get("file"), str) and REL.fullmatch(en["file"])
                                            and isinstance(en.get("key"), str) and KEY.fullmatch(en["key"]))):
            errors.append("agent.plugins is where it keeps the plugins an account installed (installed) and the setting that says which are on (enabled: file and key)")
        else:
            out["plugins"] = {"installed": p["installed"], **({"enabled": {"file": en["file"], "key": en["key"]}} if en else {})}
    if a.get("skills") is not None:
        k = a["skills"]
        if not _only(k, "agent.skills", errors) or not (isinstance(k.get("dir"), str) and SKILLS_DIR.fullmatch(k["dir"]) and ".." not in k["dir"].split("/")):
            errors.append("agent.skills.dir is the folder its program reads agent skills from, under the account's home: "
                          "one inside its own folder, e.g. .foo/skills, or .agents/skills, the folder agents share")
        else:
            out["skills"] = {"dir": k["dir"]}
    if a.get("elsewhere") is not None:
        got = _elsewhere(a["elsewhere"], errors)
        if got:
            out["elsewhere"] = got
    return out if len(errors) == bad else None


def hooks_place_checked(h, errors, official=False):
    """Where an adapter's hooks file and its log live, checked: its own
    home (a variable of its own that names it, else its folder under the
    account's), whether the file keeps a person's own hooks, where a
    conversation's log is found, and the matchers its settings take. {}
    with nothing said; None with the reasons."""
    bad, out = len(errors), {}
    if h.get("home_env") is not None:
        if not (isinstance(h["home_env"], str) and packformat.env_name_ok(h["home_env"])):
            errors.append("agent.hooks.home_env is a variable of the agent's own that names its home")
        else:
            out["home_env"] = h["home_env"]
    if h.get("home") is not None:
        if not (isinstance(h["home"], str) and REL.fullmatch(h["home"])):
            errors.append("agent.hooks.home is its own folder under the account's home, e.g. .foo")
        else:
            out["home"] = h["home"]
    if h.get("keep") is not None:
        if h["keep"] != "others":
            errors.append('agent.hooks.keep is "others" for a hooks file a person\'s own hooks are kept in beside AerieOS\'s')
        else:
            out["keep"] = "others"
    if h.get("log") is not None:
        lg = h["log"]
        if not _only(lg, "agent.hooks.log", errors) or lg.get("from") not in ("payload", "search", "own") \
                or (lg.get("from") == "own" and not official) \
                or not all(lg.get(k) is None or (isinstance(lg[k], str) and GLOB.fullmatch(lg[k]) and "*" not in lg[k]) for k in ("else", "under", "file")) \
                or (lg.get("from") == "search" and not (lg.get("under") and lg.get("file"))):
            errors.append("agent.hooks.log says where a conversation's log is: from payload (its hook names it, else at a path under its home) "
                          "or search (under a folder of its home, a file with {session} in its path)")
        else:
            out["log"] = {k: lg[k] for k in ("from", "else", "under", "file") if lg.get(k) is not None}
    if h.get("matchers") is not None:
        ms = h["matchers"]
        if not official or not (isinstance(ms, dict) and all(isinstance(k, str) and KEY.fullmatch(k) and isinstance(v, str) and KEY.fullmatch(v) for k, v in ms.items())):
            errors.append("agent.hooks.matchers (which of an event's kinds a hook in its settings takes) is an AerieOS entry's alone")
        else:
            out["matchers"] = dict(ms)
    return out if len(errors) == bad else None


def says_more(a):
    """Whether an adapter says any of the words this module holds: what
    makes its manifest one of the pack format that brought them."""
    h = a.get("hooks") if isinstance(a.get("hooks"), dict) else {}
    return a.get("launch") is not None or any(a.get(k) is not None for k in ("efforts", "model_from", "state_from", "title", "pasted", "log", "page", "mcp", "plugins")) \
        or any(h.get(k) is not None for k in ("home_env", "home", "keep", "log", "matchers")) or h.get("shape") in ("settings", "plugin")
