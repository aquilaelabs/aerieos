"""Behind `aerie diag` (cmd_diag in bb): the controller's diagnostics, printed as
sections or as the JSON they came as.

Arguments: the sections wanted, or none for all of them. The auth header
is bbapi's own (AERIE_AUTH_HEADER, from api_py in aerie) and AERIE_DIAG_JSON is
"1" for the JSON. With AERIE_DIAG_FILE set (aerie diag read FILE) nothing is
asked of a controller: the report is read from the archive a person
downloaded from one (Controller settings, Download diagnostics) and printed
the same way.
"""
import json
import os
import sys
from say import SAY


def from_file(path, sections, opts):
    """The report out of a downloaded archive, shaped as /api/diag answers:
    the sections asked for (all of them with none named), and `log` from
    the archive's logs/ where it is asked for by name. A dict with only
    `error` where the file is not such an archive."""
    import zipfile
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            if "diagnostics.json" not in names:
                return {"error": f"{path} is not a diagnostics download: it holds no diagnostics.json"}
            rep = json.loads(z.read("diagnostics.json").decode("utf-8", "replace"))
            if not isinstance(rep, dict) or not isinstance(rep.get("format"), int):
                return {"error": f"{path}'s diagnostics.json is not a report"}
            if rep["format"] > 1:
                return {"error": f"{path} was written in format {rep['format']}, which this aerie does not read: a newer AerieOS wrote it"}
            held = [k for k in rep if k not in ("format", "at")]
            kept = sorted(n[5:-4] for n in names if n.startswith("logs/") and n.endswith(".log"))
            unknown = [x for x in sections if x != "log" and x not in held]
            if unknown:
                return {"error": f"no section {', '.join(unknown)} in {path}: it holds {', '.join(held + (['log'] if kept else []))}"}
            out = {"at": rep.get("at")}
            for k in (sections or held):
                if k != "log":
                    out[k] = rep[k]
            if "log" in sections:
                stream = opts.get("stream") or "dashboard"
                if opts.get("boot"):
                    return {"error": "a download holds the start it was taken in: an earlier start's log is not in it"}
                if stream not in kept:
                    return {"error": f"no log called {stream[:40]} in {path}: it holds {', '.join(kept) or 'none'}"}
                try:
                    n = max(1, int(opts.get("lines") or 300))
                except ValueError:
                    return {"error": "lines is a number"}
                want = " ".join(str(opts.get("grep") or "").split())
                lines = [x for x in z.read(f"logs/{stream}.log").decode("utf-8", "replace").split("\n") if x]
                if want:
                    lines = [x for x in lines if want.lower() in x.lower()]
                out["log"] = {"file": f"{stream}.log", "written": "when the download was taken", "grep": want, "lines": lines[-n:]}
            return out
    except (OSError, zipfile.BadZipFile, ValueError) as e:
        return {"error": f"{path} could not be read as a diagnostics download ({type(e).__name__})"}


body = {"sections": sys.argv[1:]} if sys.argv[1:] else {}
# The log section's own, from aerie diag log's options (AERIE_DIAG_LINES and
# the rest, set only when given).
for key, env in (("lines", "AERIE_DIAG_LINES"), ("grep", "AERIE_DIAG_GREP"), ("stream", "AERIE_DIAG_STREAM"), ("boot", "AERIE_DIAG_BOOT")):
    if os.environ.get(env):
        body[key] = os.environ[env]
if os.environ.get("AERIE_DIAG_FILE"):
    d = from_file(os.environ["AERIE_DIAG_FILE"], sys.argv[1:], body)
else:
    import bbapi
    d = bbapi.call("/api/diag", body, timeout=60)
if d.get("error") and len(d) == 1:
    sys.exit(f"{SAY} ERROR: {d['error']}")
if os.environ["AERIE_DIAG_JSON"] == "1":
    # A document with its format number, as --json is on every verb.
    print(json.dumps({"format": 1, "kind": "diag", **d}, indent=2))
    raise SystemExit(0)


def head(t):
    print(f"\n== {t} ==")


for name, v in d.items():
    if name == "at":
        if os.environ.get("AERIE_DIAG_FILE") and v:
            import time
            print(f"read from {os.environ['AERIE_DIAG_FILE']}, taken {time.strftime('%d %b %Y %H:%M', time.localtime(v))}: the times below are as they were then")
        continue
    head(name)
    if isinstance(v, dict) and set(v) == {"error"}:
        print(f"  could not read: {v['error']}")
    elif name == "controller":
        print(f"  {v.get('version') or v.get('rev')} built {v.get('built')}, up {v.get('uptime')}")
        print(f"  ships agent {v.get('agent_shipped')}, bundle {v.get('bundle')}, {v.get('git')}")
    elif name == "images":
        print("\n".join(f"  {x}" for x in v) or "  none recorded")
    elif name == "settings":
        print("\n".join(f"  {k} = {val}" for k, val in v.items()) or "  none")
    elif name == "tunnel":
        if not v.get("configured"):
            print(f"  no token set{'' if v.get('installed') else '; cloudflared is not in this image'}")
        else:
            state = ("registered" if v.get("registered") else "running, not registered") if v.get("running") else "not running"
            reach = {True: "its name reaches this controller", False: "its name does NOT reach this controller"}.get(v.get("reaches"), "its name not asked yet")
            print(f"  {v.get('host') or 'no hostname set'}: {state}{', since ' + v['since'] if v.get('since') else ''}; {reach}")
            for k in ("said", "error"):
                if v.get(k):
                    print(f"    {v[k]}")
            for line in v.get("tail") or []:
                print(f"    | {line}")
    elif name == "doctor":
        print(f"  ran {v.get('when')}")
        for c in v.get("checks") or []:
            print(f"  [{c['level']}] {c['text']}")
            if c["level"] in ("FAIL", "warn") and c.get("detail"):
                print("\n".join(f"         {x}" for x in c["detail"].splitlines()))
    elif name == "nodes":
        for n in v:
            se, vw = n["session"], n["views"]
            print(f"  {n['name']}: {n['state']}{'' if n['live'] else ', not answering'}, seen {n['last_seen']}, "
                  f"agent {n['agent']}{', built ' + n['agent_built'][:10] if n.get('agent_built') else ''}{'' if n['agent_current'] else ' (not the shipped one)'}, {n['git'] or 'git ?'}")
            print(f"    sessions {'up' if se['up'] else 'down: ' + (se['why'] or '?')}, "
                  f"views {'built' if vw['built'] else 'not built: ' + (vw['why'] or '?')}, bundle {se['bundle'] or '?'}")
            for e in n.get("mount_errors") or []:
                print(f"    mount: {e}")
    elif name == "plugins":
        for r in v:
            print(f"  {r['account']} on {r['node']}: {', '.join(r['plugins'])}")
        if not v:
            print("  none installed by anybody")
    elif name == "jobs":
        print("  (aerie jobs ID prints one's log)")
        print("  last 24h: " + (", ".join(f"{k} {c}" for k, c in sorted(v.get("last_24h", {}).items())) or "none"))
        for j in v.get("failed") or []:
            print(f"  {j['when']:>8}  {j.get('id', ''):<11} {j['state']:<9} {j['type']:<6} {j['project'] or '-'} on {j['node'] or '-'}"
                  f"{' exit ' + str(j['exit']) if j['exit'] is not None else ''}{': ' + j['error'] if j['error'] else ''}")
    elif name == "log":
        # The controller's own words, as it wrote them: no indent, so a line
        # reads and copies as the file has it.
        print(f"  {v.get('file')}, last written {v.get('written')}"
              + (f", the lines holding '{v['grep']}'" if v.get("grep") else "") + f": {len(v.get('lines') or [])} lines")
        print("\n".join(v.get("lines") or []) or "  (none)")
    elif name == "errors":
        print("\n".join(f"  {x}" for x in v) or "  nothing that looks like a fault")
    elif name == "audit":
        for a in v:
            print(f"  {a['when']:>8}  {a['who']:<24} {a['action']}  {a['target']}")
    elif name == "reports":
        # What sessions said about AerieOS, kept until a person clears
        # them in Controller settings.
        if not v:
            print("  none")
        for r in v:
            print(f"  #{r['id']}  {r.get('when') or ''}  {r.get('project') or 'general (no space)'}"
                  + (f", {r['by']}'s session" if r.get("by") else "")
                  + (f" on {r['node']}" if r.get("node") else "")
                  + (f", build {r['build']}" if r.get("build") else ""))
            print(f"      {r.get('text')}")
            if r.get("conversation"):
                c = r["conversation"]
                print(f"      with the reporter's conversation, {round((c.get('bytes') or 0) / 1024)} KB"
                      + (" (its last part)" if c.get("cut") else "") + ": in aerie diag --json reports, and the download")
            if r.get("area"):
                print(f"      area: {r['area']}")
            if r.get("repro"):
                print(f"      repro: {r['repro']}")
            if r.get("reproduces") and r["reproduces"] != "untried":
                print(f"      reproduces: {r['reproduces']}")
