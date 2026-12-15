#!/usr/bin/env python3
"""The official packs: every shipped toolchain
(config/toolchains.json) and every service AerieOS deploys (the model
router, nginx, the scanners) written as a pack in bbtool.json's format under
packs/, beside the coding agents this release carries, which are packs
already (packs/agents/NAME: a manifest with its install and verify scripts,
kept by hand and read by agents.py). All are tagged official and carried by
the vetted catalog (--catalog), whose mirror is how an install with no
network takes them. The installer and the services still read their own
tables; their packs are those tables in the one format, and this script's
--check holds the two to each other in aerie lint, and each agent's pack to
the one reading of a pack's.

    tools/packs-export.py --write     write packs/official/* and packs/services/* bbtool.json, and beside a
                                      toolchain's the icon its row names (config/pack-icons)
    tools/packs-export.py --check     fail when what is written is not what the tables say, an icon is not its
                                      source's bytes or not the image its name says, or an agent's pack does not read
    tools/packs-export.py --catalog DIR          write the same folders under DIR/packs/ (the catalog's checkout)
    tools/packs-export.py --catalog DIR --only NAME...
                                                 write the folders named alone, the rest left as the catalog has them
    tools/packs-export.py --catalog DIR --index  rewrite DIR/index.json's official entries from DIR's HEAD commit
    tools/packs-export.py --catalog DIR --entry FOLDER... [--commit REF] [--tier TIER] [--topics T,T]
                                                 write the index entry of any folder under DIR/packs from its own
                                                 manifest at REF (DIR's HEAD when none is named): a pack's bbtool.json or
                                                 an app's bbapp.json and compose. TIER for a folder with no entry yet;
                                                 T,T what the entries named are about, one to three of the catalog's topics.
    tools/packs-export.py --catalog DIR --take [--only NAME...]
                                                 the other way: each shipped toolchain's row in config/toolchains.json
                                                 written from the recipe the catalog's index pins for it (--write
                                                 then writes the manifest the catalog pins), so what a release
                                                 carries is what the catalog proved; one whose pinned recipe does not
                                                 make the same manifest back is left and said
    tools/packs-export.py --catalog DIR --entry FOLDER... --moved
                                                 the entries are moved pins alone (a newer version and what it is held
                                                 to, as the catalog's scheduled job moves them and its own check holds):
                                                 the proof of anything but a coding agent goes with its pin. Without
                                                 it a changed entry is unproven until it is walked
    tools/packs-export.py --catalog DIR --drop-older N
                                                 drop every older pin written in pack format N; with --index or
                                                 --entry too, after they wrote
    tools/packs-export.py --catalog DIR --index|--entry FOLDER... --kinds
                                                 write what each entry written is in the one word (kind agent or
                                                 toolchain, a tool pack saying none) in place of the agent mark: asked
                                                 once no listed release reads the mark alone (the catalog's check
                                                 holds an entry to each), and kept by every later write of that entry
The catalog (the operator: the shipped toolchains and agents live
in the catalog repository): every official pack is a folder of that repository,
and its index entry pins the catalog's own commit, the folder as `path`, and
the sha256 of `git archive --format=tar COMMIT PATH`. Two commits, since an
index cannot pin the commit that holds it: --catalog writes the folders to
commit first, --index then pins that commit; the maintainer signs the index.

No entry is typed: what an entry repeats of its manifest (its pack format, the
framework's version, its platforms, its label, the release lines it works with,
what its downloads are held to, a recipe's rev) is read from the folder at the
commit, fetched and held as an install would, and what is the entry's own (its
tier, its topics, the day it was added, whether it is withdrawn) is kept from
the entry the index has. A folder that is as one of its entry's pins has it
keeps that pin, whatever commit is asked for.

A pin is placed by its pack format. One in a format past the entry's newest
becomes its newest, and the pin that was there is kept under `older`, for the
releases that read only its format (packformat.pin_for); one in the newest's
format takes its place; one in an earlier format (--commit, a commit where the
folder holds the earlier manifest) takes the place of that format's older pin.
An older pin is dropped only by --drop-older, once no listed release takes it.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts", "dashboard"))
import agents    # noqa: E402
import catalogrows  # noqa: E402
import packformat  # noqa: E402
import toolpacks  # noqa: E402

PACKS = os.path.join(ROOT, "packs")


def toolchain_packs():
    """[(path, manifest)] for every shipped toolchain."""
    with open(os.path.join(ROOT, "config", "toolchains.json"), encoding="utf-8") as f:
        rows = json.load(f)["toolchains"]
    out = []
    for r in rows:
        # The row as its manifest, by the one writer the controller reads
        # it back with (catalogrows.row_of) when the catalog's is newer.
        m = catalogrows.manifest_of(r)
        # The folder is the name with its colon as a hyphen (android:emulator
        # under android-emulator), a folder name every system takes.
        out.append((os.path.join(PACKS, "official", r["name"].replace(":", "-"), "bbtool.json"), m))
    return out


def agent_packs():
    """[(path, manifest)] for every coding agent this release carries: its
    pack's manifest as its folder has it. The folder is the source; nothing
    here writes it."""
    return [(os.path.join(agents.BUNDLED, i, "bbtool.json"), agents.bundled_manifest(i)) for i in agents.bundled_ids()]


# What an agent's pack is beside its manifest: every other file of its
# folder but what is the catalog's own to keep there.
CATALOGS_OWN = (packformat.HISTORY,)


def agent_files(folder):
    """The files of an agent's pack folder, as paths under it."""
    out = []
    for base, _dirs, files in os.walk(folder):
        out += [os.path.relpath(os.path.join(base, f), folder) for f in files]
    return sorted(f for f in out if f not in CATALOGS_OWN)


# Where a shipped toolchain's icon is kept: one file beside the table whose
# rows name it, so the seven Android rows share one and the controller's
# image, which carries config/ and not packs/official, has it to serve.
ICONS = os.path.join(ROOT, "config", "pack-icons")


def icon_files(packs):
    """[(a pack's icon file, its source)] for every toolchain pack whose
    manifest names an icon: the file the row names under config/pack-icons,
    written beside the manifest under the same name. An agent's pack keeps
    its own in its folder, and a service names none."""
    return [(os.path.join(os.path.dirname(path), m["icon"]), os.path.join(ICONS, m["icon"]))
            for path, m in packs if m.get("icon") and not _is_agent(path)]


def icons_refused(packs):
    """[(path, why)] for every icon a pack names that is not there to read
    or is not the image its name says, as an install would refuse it
    (toolpacks.icon_refused): a toolchain's at its source, an agent's in
    its folder."""
    out = []
    named = [(src, src) for _dst, src in icon_files(packs)] \
        + [(os.path.join(os.path.dirname(path), m["icon"]),) * 2 for path, m in packs if m.get("icon") and _is_agent(path)]
    for path, _ in sorted(set(named)):
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except OSError:
            out.append((path, "is named as an icon and is not there"))
            continue
        why = toolpacks.icon_refused(raw, path.rsplit(".", 1)[-1].lower())
        if why:
            out.append((path, why))
    return out


def stray_icons(packs):
    """The image files in a written pack's folder that its manifest does
    not name: an icon a row stopped naming, left behind."""
    out = []
    for path, m in packs:
        if _is_agent(path):
            continue
        d = os.path.dirname(path)
        for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if f.rsplit(".", 1)[-1].lower() in toolpacks.ICON_TYPES and f != m.get("icon"):
                out.append(os.path.join(d, f))
    return out


def _same(a, b):
    try:
        with open(a, "rb") as fa, open(b, "rb") as fb:
            return fa.read() == fb.read()
    except OSError:
        return False


def service_packs():
    """[(path, manifest)] for every deployed thing of AerieOS's that is a pack."""
    import services
    return [(os.path.join(PACKS, "services", m["name"], "bbtool.json"), m) for m in services.packs()]


def text(m):
    return json.dumps(m, indent=1, sort_keys=True) + "\n"


def catalog_dir_paths(root):
    """[(path under DIR, manifest, index name)] for every official pack."""
    out = []
    for path, m in toolchain_packs() + agent_packs() + service_packs():
        rel = os.path.relpath(path, PACKS)                     # official/NAME/bbtool.json
        out.append((os.path.join(root, "packs", rel), m, rel.split(os.sep)[1]))
    return out


def _is_agent(path):
    return os.path.basename(os.path.dirname(os.path.dirname(path))) == "agents"


def _version_ahead(path, m):
    """(the catalog's version, this tree's) where the catalog's copy of an
    agent's pack names a later version than this tree's: another one, with
    this tree's among the versions its history there moved on from. None
    otherwise."""
    try:
        with open(path, encoding="utf-8") as f:
            there = json.load(f)
        with open(os.path.join(os.path.dirname(path), packformat.HISTORY), encoding="utf-8") as f:
            hist = json.load(f).get("history")
    except (OSError, ValueError, AttributeError):
        return None
    theirs, mine = packformat.version_of(there), packformat.version_of(m)
    if theirs and mine and theirs != mine and any(isinstance(h, dict) and h.get("was") == mine for h in hist or []):
        return theirs, mine
    return None


def _rev(m):
    """A pack's recipe revision, as the catalog's copy and this tree's are
    compared by: a shipped toolchain's row's (`rev` in the pack), 0 for a
    pack that carries none."""
    def n(v):
        return v if isinstance(v, int) and not isinstance(v, bool) else 0
    m = m if isinstance(m, dict) else {}
    ship = m.get("shipped") if isinstance(m.get("shipped"), dict) else {}
    return max(n(m.get("rev")), n(ship.get("rev")))


def _image_said(ref):
    """An image reference as a history's move says it: its tag and the
    first twelve of its digest, or "" for one that carries no digest."""
    got = packformat.image_parts(ref) or {}
    return f"{got.get('tag')} {got['digest'][7:19]}" if got.get("digest") else ""


def _images_ahead(path, m):
    """(the catalog's image, this tree's) for the first image the catalog's
    copy of a pack names another reference for than this tree's, where its
    history there says it moved on from this tree's. A pack that runs
    images carries no rev and no version, so its history is the one word
    on which way a difference went. None otherwise."""
    mine = m.get("images") if isinstance(m, dict) and isinstance(m.get("images"), dict) else {}
    if not mine:
        return None
    try:
        with open(path, encoding="utf-8") as f:
            there = json.load(f)
        with open(os.path.join(os.path.dirname(path), packformat.HISTORY), encoding="utf-8") as f:
            hist = json.load(f).get("history")
    except (OSError, ValueError, AttributeError):
        return None
    theirs = there.get("images") if isinstance(there, dict) and isinstance(there.get("images"), dict) else {}
    left = {mv.get("from") for h in (hist if isinstance(hist, list) else []) if isinstance(h, dict)
            for mv in (h.get("moved") if isinstance(h.get("moved"), list) else []) if isinstance(mv, dict)}
    for key in sorted(mine):
        said = _image_said(mine[key])
        if key in theirs and theirs[key] != mine[key] and said and said in left:
            return _image_said(theirs[key]) or str(theirs[key])[:80], said
    return None


def catalog_ahead(root):
    """[(name, the catalog's rev, this tree's)] for each official pack whose
    recipe the catalog holds at a later revision than this tree, an agent's
    pack by the version it pins (_version_ahead), one that runs images by
    the image its history there moved on from (_images_ahead). A pin moved
    in the catalog between releases raises its rev there; written over from a
    tree that has not taken the move, the catalog would go back to the older
    recipe, and an install would stop reading it as the newer one."""
    out = []
    for path, m, name in catalog_dir_paths(root):
        if _is_agent(path):
            got = _version_ahead(path, m)
            if got:
                out.append((name, f"version {got[0]}", f"version {got[1]}"))
            continue
        try:
            with open(path, encoding="utf-8") as f:
                there = json.load(f)
        except (OSError, ValueError):
            continue
        if _rev(there) > _rev(m):
            out.append((name, f"rev {_rev(there)}", f"rev {_rev(m)}"))
            continue
        got = _images_ahead(path, m)
        if got:
            out.append((name, f"image {got[0]}", f"image {got[1]}"))
    return out


def catalog_write(root, only=()):
    """Write the official packs' folders under the catalog's packs/: all of
    them, or the ones named (`only`), which leaves every other folder as the
    catalog has it and asks only the named ones whether the catalog is ahead."""
    ahead = [a for a in catalog_ahead(root) if not only or a[0] in only]
    if ahead:
        sys.exit("not written: the catalog holds a later recipe than this tree for "
                 + ", ".join(f"{name} ({a} there, {b} here)" for name, a, b in ahead)
                 + ". Move this tree's pin first (tools/pins.py move NAME), so the export does not take a newer recipe back.")
    n = 0
    for path, m, name in catalog_dir_paths(root):
        if only and name not in only:
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text(m))
        # A toolchain's icon beside its manifest, as this tree's pack has it.
        for dst, src in icon_files([(path, m)]):
            import shutil
            shutil.copyfile(src, dst)
        if _is_agent(path):
            # An agent's pack is its whole folder: its install and verify
            # scripts and its icon beside the manifest, each with the mode
            # it has here.
            import shutil
            src = os.path.join(agents.BUNDLED, m["name"])
            for rel in agent_files(src):
                if rel != "bbtool.json":
                    os.makedirs(os.path.dirname(os.path.join(os.path.dirname(path), rel)), exist_ok=True)
                    shutil.copy(os.path.join(src, rel), os.path.join(os.path.dirname(path), rel))
        n += 1
    print(f"  wrote {n} official pack(s) under {os.path.join(root, 'packs')}")


# ---- the catalog's index entries ------------------------------------------------
# An entry is written from the folder it pins, never typed
# (scripts/dashboard/catalogentry.py): this is the part that reads the
# catalog's checkout and writes its index.json.
OWN_FOLDERS = ("packs/official/", "packs/agents/", "packs/services/")
CATALOG_URL = "https://github.com/aquilaelabs/aerieos-catalog"


def _git(root, *args, text=True):
    import subprocess
    return subprocess.run(["git", "-C", root, *args], capture_output=True, text=text, check=False)


def catalog_url(root):
    """The address the catalog's own entries are pinned under: its origin's."""
    return (_git(root, "remote", "get-url", "origin").stdout.strip() or CATALOG_URL).removesuffix(".git")


def index_read(root):
    try:
        with open(os.path.join(root, "index.json"), encoding="utf-8") as f:
            idx = json.load(f)
    except (OSError, ValueError):
        idx = {}
    return idx if isinstance(idx, dict) and isinstance(idx.get("packs"), list) else {"version": 1, "packs": []}


def index_write(root, idx, packs):
    """The index with these entries, stamped now, and whether it was
    written: one whose entries are all as they were is left alone, its date
    with it. What it says beside its entries (the first AerieOS that reads
    each pack format) is kept as it was."""
    import time
    if packs == idx.get("packs") and idx.get("version") == 1:
        print(f"  {os.path.join(root, 'index.json')} is as it was: nothing to write")
        return False
    idx = {**{k: v for k, v in idx.items() if k not in ("version", "generated", "packs")},
           "version": 1, "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "packs": packs}
    with open(os.path.join(root, "index.json"), "w", encoding="utf-8") as f:
        json.dump(idx, f, indent=1)
        f.write("\n")
    # A format an entry is written in and the index does not date is said:
    # the catalog's own check refuses to sign an index that leaves it out.
    since = idx.get("formats") if isinstance(idx.get("formats"), dict) else {}
    for fmt in sorted({p.get("format", 1) for e in packs for p in (e, *(e.get("older") or [])) if isinstance(p.get("format", 1), int)}):
        if fmt > 1 and str(fmt) not in since:
            print(f"  [note] the index's formats does not say which AerieOS first reads pack format {fmt}: add it before signing")
    return True


def entry_at(root, folder, commit, was=None, tier="", url="", topics=None):
    """(entry, said, why) for one folder under the catalog's packs/ at
    `commit`: its index entry written from its own manifest there
    (catalogentry.said_at, the folder fetched from the checkout as an
    install fetches it), over the entry the index holds for it (`was`).
    The tier is the entry's own: official for the folders AerieOS's own
    packs are kept in, else the one it has, else the one named."""
    import hashlib
    import catalogentry
    folder = folder.strip("/")
    tier = "official" if folder.startswith(OWN_FOLDERS) else tier or (was or {}).get("tier") or ""
    if tier not in packformat.TIERS or (tier == "official") != folder.startswith(OWN_FOLDERS):
        return None, "", f"it has no entry yet: name its tier with --tier ({', '.join(t for t in packformat.TIERS if t != 'official')})"
    tree = _git(root, "rev-parse", "--verify", "-q", f"{commit}:{folder}").stdout.strip()
    if not tree:
        return None, "", f"it is not in the catalog at {commit[:12]}"
    # A folder that is as one of the entry's pins has it (the same tree at
    # that pin's commit) keeps that pin: an archive names its commit, so a
    # new commit alone would read as a new pin, and everything kept from
    # the entry would be offered an update that changes nothing.
    for held in (was or {}), *((was or {}).get("older") or []):
        at = str(held.get("commit") or "") if isinstance(held, dict) else ""
        if at and at != commit and _git(root, "rev-parse", "--verify", "-q", f"{at}:{folder}").stdout.strip() == tree:
            commit = at
            break
    tar = _git(root, "archive", "--format=tar", commit, folder, text=False)
    if tar.returncode != 0:
        return None, "", f"it is not in the catalog at {commit[:12]}"
    # A Docker app is the folder with a bbapp.json; any other is a pack.
    kind = "app" if _git(root, "cat-file", "-e", f"{commit}:{folder}/bbapp.json").returncode == 0 else "pack"
    # The checkout is read in a pack's place, which the controller's fetch
    # allows in the source tree alone (scripts/dashboard/seams.py): this
    # tool runs from one.
    os.environ.update(AERIE_TOOLPACKS_FILE_URLS="1")
    pin, own, why = catalogentry.said_at("file://" + os.path.abspath(root), commit, hashlib.sha256(tar.stdout).hexdigest(), folder, kind,
                                         official=tier == "official")
    if why:
        return None, "", why
    if was and was.get("name") != own["name"]:
        return None, "", f"its manifest names it {own['name']}, and its entry is {was.get('name')}"
    if not (own.get("maker") or (was or {}).get("maker")):
        return None, "", "its manifest names no maker: an entry says who its tool is by"
    if topics and packformat.topics_refused({"topics": topics}):
        return None, "", packformat.topics_refused({"topics": topics})
    entry, said = catalogentry.entry_with(was, pin, own, tier, url or catalog_url(root), folder, topics, kinds=WRITE_KINDS, moved_pin=MOVED_PIN)
    return entry, said, ""


def dropped(packs, drop):
    """The entries with the older pins of each format named dropped, said."""
    import catalogentry
    for fmt in drop:
        packs, n = catalogentry.drop_older(packs, fmt)
        print(f"  dropped {n} older pin(s) written in pack format {fmt}")
    return packs


def catalog_head(root):
    """The catalog's HEAD commit, or "" with the reason said: packs/ must
    be committed, since an entry pins a commit that holds its folder."""
    head = _git(root, "rev-parse", "HEAD").stdout.strip()
    if not head or _git(root, "status", "--porcelain", "packs").stdout.strip():
        print("  [FAIL] packs/ in the catalog is not committed: commit the folders first, then the index pins that commit")
        return ""
    return head


def catalog_index(root, drop=()):
    """DIR/index.json with an official entry per pack exported from this
    tree, each written from its folder at DIR's HEAD (entry_at); other
    entries kept. An entry that moves to a newer pack format keeps the pin
    it had as an older one. An official entry this tree does not export is
    kept as it is and said: a release listed there may still take it, and
    taking one away is a person's choice (its `withdrawn`), never this
    tool's."""
    head = catalog_head(root)
    if not head:
        return 1
    idx, url = index_read(root), catalog_url(root)
    have = {p.get("name"): p for p in idx["packs"] if isinstance(p, dict) and p.get("tier") == "official"}
    kept = [p for p in idx["packs"] if isinstance(p, dict) and p.get("tier") != "official"]
    new, bad = [], 0
    for path, _m, name in catalog_dir_paths(root):
        folder = os.path.relpath(os.path.dirname(path), root)
        entry, said, why = entry_at(root, folder, head, have.get(name), "official", url)
        if why:
            print(f"  [FAIL] {name}: {why}")
            bad += 1
            continue
        if said:
            print(f"  {name}: {said}")
        if not entry.get("topics"):
            print(f"  [note] {name} names no topics, which the catalog's check asks of every entry: --entry {folder} --topics a,b")
        new.append(entry)
    if bad:
        print("  nothing was written")
        return 1
    # Not this tree's to drop: it stays where it was, after the ones written.
    wrote = {e["name"] for e in new}
    left = [p for name, p in have.items() if name not in wrote]
    for p in left:
        print(f"  [note] {p.get('name')} is an official entry this tree does not export: kept as it was")
    kept = left + kept
    if index_write(root, idx, dropped(new + kept, drop)):
        moved = sum(1 for e in new if e != have.get(e["name"]))
        print(f"  wrote {len(new)} official entries from {head[:12]} ({moved} changed, {len(kept)} others kept) in {os.path.join(root, 'index.json')}; sign it")
    return 0


def catalog_entries(root, folders, commit="", tier="", drop=(), topics=None):
    """DIR/index.json with the entry of each folder named, any folder under
    DIR/packs, written from its own manifest at `commit` (DIR's HEAD when
    none is named): in the place of the entry the index has for it, or
    after the others where it has none. Nothing else of the index changes."""
    head = catalog_head(root)
    if not head:
        return 1
    if commit:
        got = _git(root, "rev-parse", "--verify", f"{commit}^{{commit}}").stdout.strip()
        if not got:
            print(f"  [FAIL] {commit} is no commit of the catalog")
            return 1
        commit = got
    idx, url = index_read(root), catalog_url(root)
    packs, bad = [p for p in idx["packs"] if isinstance(p, dict)], 0
    for folder in folders:
        folder = os.path.relpath(os.path.abspath(folder), os.path.abspath(root)) if os.path.isabs(folder) else folder.strip("/")
        if not folder.startswith("packs/") or ".." in folder.split("/"):
            print(f"  [FAIL] {folder}: an entry's folder is under the catalog's packs/")
            bad += 1
            continue
        at = next((i for i, p in enumerate(packs) if (p.get("path") or "").strip("/") == folder), None)
        entry, said, why = entry_at(root, folder, commit or head, packs[at] if at is not None else None, tier, url, topics)
        if why:
            print(f"  [FAIL] {folder}: {why}")
            bad += 1
            continue
        if at is None and any(p.get("name") == entry["name"] for p in packs):
            print(f"  [FAIL] {folder}: the index has another entry named {entry['name']}")
            bad += 1
            continue
        was = packs[at] if at is not None else None
        print(f"  {entry['name']}: " + ("as the index has it" if entry == was else (said or (f"pinned at {entry['commit'][:12]}" if was else f"added at {entry['commit'][:12]}"))))
        if at is None:
            packs.append(entry)
        else:
            packs[at] = entry
    if bad:
        print("  nothing was written")
        return 1
    if index_write(root, idx, dropped(packs, drop)):
        print(f"  wrote {os.path.join(root, 'index.json')}; sign it")
    return 0


def catalog_drop(root, drop):
    """DIR/index.json with the older pins of the formats named dropped,
    and nothing else changed."""
    idx = index_read(root)
    if index_write(root, idx, dropped([p for p in idx["packs"] if isinstance(p, dict)], drop)):
        print(f"  wrote {os.path.join(root, 'index.json')}; sign it")
    return 0


def _values(argv, flag):
    """The values after `flag` up to the next flag, for each time it is said."""
    out = []
    for i, a in enumerate(argv):
        if a == flag:
            for v in argv[i + 1:]:
                if v.startswith("--"):
                    break
                out.append(v)
    return out


# Whether this run writes each entry's kind in the one word (--kinds).
WRITE_KINDS = False
# Whether the entries written are moved pins alone (--moved, the scheduled
# job's word): a proven toolchain's proof then goes with its pin.
MOVED_PIN = False


def _ordered_as(was, new):
    """`new` with its keys in the order `was` has them, at every depth."""
    if isinstance(was, dict) and isinstance(new, dict):
        return {**{k: _ordered_as(was[k], new[k]) for k in was if k in new}, **{k: v for k, v in new.items() if k not in was}}
    return new


def _pinned(root, e):
    """The manifest the catalog at `root` pins for the entry `e`, or None."""
    import subprocess
    got = subprocess.run(["git", "-C", root, "show", f"{e['commit']}:{e['path']}/bbtool.json"], capture_output=True, check=False)
    try:
        return json.loads(got.stdout.decode("utf-8")) if got.returncode == 0 else None
    except ValueError:
        return None


def take(root, only=()):
    """Each shipped toolchain's row written from the recipe the catalog at
    `root` pins for it in its index: how many rows moved, or -1 where
    something did not read."""
    table = os.path.join(ROOT, "config", "toolchains.json")
    with open(table, encoding="utf-8") as f:
        raw = f.read()
    doc = json.loads(raw)
    if json.dumps(doc, indent=2, ensure_ascii=False) + "\n" != raw:
        print("  [FAIL] config/toolchains.json is not written as this tool writes it")
        return -1
    with open(os.path.join(root, "index.json"), encoding="utf-8") as f:
        pins = {e["name"]: e for e in json.load(f).get("packs") or [] if isinstance(e, dict) and e.get("tier") == "official"}
    moved = 0
    for i, row in enumerate(doc["toolchains"]):
        e = pins.get(row["name"].replace(":", "-"))
        if not e or (only and row["name"] not in only and e["name"] not in only):
            continue
        pinned = _pinned(root, e)
        if pinned is None:
            print(f"  [FAIL] {row['name']}: its folder could not be read at {e['commit'][:12]}")
            return -1
        # A row that already writes the pinned manifest stays as it is written.
        if catalogrows.manifest_of(row) == pinned:
            continue
        # In the order the row had its keys at every depth, what is new to it last.
        new = _ordered_as(row, catalogrows.row_of(pinned))
        if catalogrows.manifest_of(new) != pinned:
            print(f"  [left] {row['name']}: the recipe pinned at {e['commit'][:12]} does not make the same manifest back from a row")
            continue
        if new != row:
            doc["toolchains"][i] = new
            moved += 1
            print(f"  {row['name']}: the row is the recipe pinned at {e['commit'][:12]} (rev {catalogrows.rev_of(row)} to {catalogrows.rev_of(new)})")
    if moved:
        with open(table, "w", encoding="utf-8") as f:
            f.write(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    # Which pin each row is, and whether that pin is proven: what the
    # release rule proofs holds a carried recipe to (proofs.recipes).
    import proofs
    took = {}
    for row in doc["toolchains"]:
        e = pins.get(row["name"].replace(":", "-"))
        if e and catalogrows.manifest_of(row) == _pinned(root, e):
            took[e["name"]] = {"commit": e["commit"], "sha256": proofs.recipe_digest(catalogrows.manifest_of(row)),
                               **({"proof": e["proof"]} if isinstance(e.get("proof"), dict) else {})}
    with open(os.path.join(ROOT, "config", "proofs", proofs.RECIPES), "w", encoding="utf-8") as f:
        f.write(json.dumps({"about": "The catalog pin each shipped toolchain's recipe was taken from (tools/packs-export.py --catalog DIR --take), "
                                     "the recipe's digest and that pin's proof.", "recipes": took}, indent=1) + "\n")
    print(f"  {moved} row(s) moved to the catalog's pins" + ("; write the packs again (--write)" if moved else ""))
    return moved


def main(argv):
    global WRITE_KINDS, MOVED_PIN  # noqa: PLW0603
    WRITE_KINDS = "--kinds" in argv
    MOVED_PIN = "--moved" in argv
    want = toolchain_packs() + agent_packs() + service_packs()
    if "--catalog" in argv:
        root = (_values(argv, "--catalog") or [""])[0]
        if not os.path.isdir(os.path.join(root, "packs")):
            print("  [FAIL] --catalog names a checkout of the catalog, with its packs/")
            return 1
        drop = _values(argv, "--drop-older")
        if not all(d.isdigit() and int(d) >= 1 for d in drop) or ("--drop-older" in argv and not drop):
            print("  [FAIL] --drop-older names the pack format whose older pins go, a whole number")
            return 1
        drop = [int(d) for d in drop]
        if "--take" in argv:
            return 1 if take(root, tuple(_values(argv, "--only"))) < 0 else 0
        if "--index" in argv:
            return catalog_index(root, drop)
        if "--entry" in argv:
            folders = _values(argv, "--entry")
            if not folders:
                print("  [FAIL] --entry names a folder under the catalog's packs/")
                return 1
            topics = [t for v in _values(argv, "--topics") for t in v.split(",") if t]
            return catalog_entries(root, folders, (_values(argv, "--commit") or [""])[0], (_values(argv, "--tier") or [""])[0], drop, topics)
        if drop:
            return catalog_drop(root, drop)
        bad = sum(1 for _p, m in want if toolpacks.validate(m, shipped=(), official=True)[1]) + len(icons_refused(want))
        if bad:
            return 1
        only = _values(argv, "--only")
        known = {name for _p, _m, name in catalog_dir_paths(root)}
        if ("--only" in argv and not only) or set(only) - known:
            print("  [FAIL] --only names official packs: " + (", ".join(sorted(set(only) - known)) or "none named") + " is not one")
            return 1
        catalog_write(root, tuple(only))
        return 0
    bad = 0
    # Official by these tables' word: each manifest is written from a row
    # AerieOS ships (validate takes that from its caller, never the manifest).
    for path, m in want:
        clean, errors = toolpacks.validate(m, shipped=(), official=True)
        if errors:
            print(f"  [FAIL] {os.path.relpath(path, ROOT)}: " + "; ".join(errors))
            bad += 1
    for path, why in icons_refused(want):
        print(f"  [FAIL] {os.path.relpath(path, ROOT)}: {why}")
        bad += 1
    if bad:
        return 1
    if "--write" in argv:
        import shutil
        made = [(path, m) for path, m in want if not _is_agent(path)]
        for path, m in made:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text(m))
        # Each icon a row names beside its manifest, and none a row no
        # longer names: nothing else of a folder is touched.
        for dst, src in icon_files(made):
            shutil.copyfile(src, dst)
        for path in stray_icons(made):
            os.remove(path)
        print(f"  wrote {len(made)} pack(s) under packs/; the coding agents' packs are kept by hand")
        return 0
    wanted = {os.path.relpath(p, ROOT) for p, _ in want}
    for path, m in want:
        try:
            with open(path, encoding="utf-8") as f:
                have = f.read()
        except OSError:
            have = ""
        if have != text(m):
            print(f"  [FAIL] {os.path.relpath(path, ROOT)} is not " + ("laid out as a manifest is kept (one space a level, its keys in order)"
                  if _is_agent(path) else "what the table says: tools/packs-export.py --write rewrites it"))
            bad += 1
    for dst, src in icon_files(want):
        if not _same(dst, src):
            print(f"  [FAIL] {os.path.relpath(dst, ROOT)} is not {os.path.relpath(src, ROOT)}, the icon its row names: tools/packs-export.py --write copies it")
            bad += 1
    for path in stray_icons(want):
        print(f"  [FAIL] {os.path.relpath(path, ROOT)} is an icon its manifest does not name: tools/packs-export.py --write removes it")
        bad += 1
    for sub in ("official", "agents", "services"):
        d = os.path.join(PACKS, sub)
        for name in (os.listdir(d) if os.path.isdir(d) else []):
            rel = os.path.join("packs", sub, name, "bbtool.json")
            if rel not in wanted:
                print(f"  [FAIL] {rel} " + ("is no manifest AerieOS reads: every folder of packs/agents is an agent's pack" if sub == "agents"
                                            else "names nothing the tables ship any more: remove it"))
                bad += 1
    if not bad:
        print(f"  [ok]   {len(want)} official pack(s) match the tables")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
