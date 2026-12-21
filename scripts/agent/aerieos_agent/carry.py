"""The programs that carry a container's data: pack on the node it leaves,
unpack on the node it arrives at, rename where it is renamed while down.
The controller names one and its arguments in a compose plan's step
({"carry": NAME, "args": [...]}) and the agent runs its own copy, so the
root agent on the controller's own machine, which runs docker and nothing
the controller hands it as a program, can carry data too: what runs is a
lookup in this table, never text that came with the job."""

# Every volume of the compose project, and the data directory, packed into
# one tar beside a manifest naming them. Arguments: the compose project,
# the tar to write, the data directory (or ""), the helper image.
PACK = r"""
import json, os, subprocess, sys, tarfile
pname, out, data, helper = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
work = os.path.dirname(out)
names = subprocess.run(["docker", "volume", "ls", "-q", "--filter",
                        "label=com.docker.compose.project=" + pname],
                       check=True, capture_output=True, text=True).stdout.split()
vols, parts = [], []
for i, v in enumerate(sorted(names)):
    part = f"vol-{i}.tgz"
    print(f"packing the volume {v}", flush=True)
    subprocess.run(["docker", "run", "--rm", "-v", f"{v}:/v:ro", "-v", f"{work}:/o", helper,
                    "tar", "czf", "/o/" + part, "-C", "/v", "."], check=True)
    vols.append({"name": v, "part": part})
    parts.append(part)
has_data = bool(data) and os.path.isdir(data)
if has_data:
    print(f"packing the data directory {data}", flush=True)
    subprocess.run(["docker", "run", "--rm", "-v", f"{data}:/v:ro", "-v", f"{work}:/o", helper,
                    "tar", "czf", "/o/data.tgz", "-C", "/v", "."], check=True)
    parts.append("data.tgz")
with open(os.path.join(work, "manifest.json"), "w") as f:
    json.dump({"project": pname, "volumes": vols, "data": has_data}, f)
with tarfile.open(out, "w") as t:
    for p in ["manifest.json", *parts]:
        t.add(os.path.join(work, p), arcname=p)
for p in ["manifest.json", *parts]:
    os.remove(os.path.join(work, p))
print(f"packed {len(vols)} volume(s)" + (" and the data directory" if has_data else ""), flush=True)
"""

# At arrival or from the row's Unpack later: the volumes made again under
# the new instance's name (labeled as compose labels its own, so compose
# takes them as its), filled, and the data directory filled. A volume
# already there with anything in it is written over, file by file, and the
# log says so: the dialog warned before the press, and a move back to a
# node that held this instance before is exactly when the newer data should
# win. Arguments: the new compose project, the old one, the tar, the data
# directory (or ""), the helper image.
UNPACK = r"""
import json, os, re, subprocess, sys, tarfile
pname, old, src, data, helper = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]
work = os.path.join(os.path.dirname(src), "in")
os.makedirs(work, exist_ok=True)
with tarfile.open(src) as t:
    t.extractall(work, filter="data")
m = json.load(open(os.path.join(work, "manifest.json")))
have = set(subprocess.run(["docker", "volume", "ls", "-q"], check=True,
                          capture_output=True, text=True).stdout.split())
for v in m.get("volumes") or []:
    name, part = str(v.get("name") or ""), str(v.get("part") or "")
    # The manifest was written on the old node, which may not be trusted:
    # a name or a part it did not pack is refused, and a volume already here
    # is written over only when it is this instance's own.
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name) or not re.fullmatch(r"vol-[0-9]{1,4}[.]tgz", part):
        sys.exit(f"the archive names a volume or a part it could not have packed: {name[:80]!r} {part[:40]!r}")
    key = name[len(old) + 1:] if name.startswith(old + "_") else name
    new = f"{pname}_{key}" if name.startswith(old + "_") else name
    if new in have:
        owner = subprocess.run(["docker", "volume", "inspect", "-f", '{{index .Labels "com.docker.compose.project"}}', new],
                               check=True, capture_output=True, text=True).stdout.strip()
        if owner != pname:
            sys.exit(f"the volume {new} here is not this instance's (it is {owner or 'no compose project'}'s), so it is not written over")
        held = subprocess.run(["docker", "run", "--rm", "-v", f"{new}:/v:ro", helper, "sh", "-c", "ls -A /v | wc -l"],
                              check=True, capture_output=True, text=True).stdout.strip()
        if held and held != "0":
            print(f"writing over what the volume {new} already holds ({held} entries at its top)", flush=True)
        else:
            print(f"filling the empty volume {new}", flush=True)
    else:
        print(f"making the volume {new}", flush=True)
        subprocess.run(["docker", "volume", "create", "--label", "com.docker.compose.project=" + pname,
                        "--label", "com.docker.compose.volume=" + key, new], check=True, capture_output=True)
    subprocess.run(["docker", "run", "--rm", "-v", f"{new}:/v", "-v", f"{work}:/i:ro", helper,
                    "tar", "xzf", "/i/" + part, "-C", "/v"], check=True)
if m.get("data"):
    if not data:
        sys.exit("the old node had a data directory and this one has no place for it")
    print(f"filling the data directory {data}", flush=True)
    subprocess.run(["docker", "run", "--rm", "-v", f"{data}:/v", "-v", f"{work}:/i:ro", helper,
                    "tar", "xzf", "/i/data.tgz", "-C", "/v"], check=True)
subprocess.run(["rm", "-rf", work, src])
print("unpacked", flush=True)
"""

# A written container renamed while down: each volume of the old compose
# project made again under the new name with compose's labels and filled
# through the helper, the old one removed, and the data directory moved.
# Arguments: the old compose project, the new one, the old data directory,
# the new one, the helper image.
RENAME = r"""
import os, subprocess, sys
old, new, data_old, data_new, helper = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]
# The data directory first, and as root inside the helper: the appdata root
# is root's, so the jobs account can neither make nor rename a directory in
# it: a volume moved and its directory left behind keeps the record on the
# old name. A rename in place, so it is
# instant and is put back if a volume below fails.
moved = False
def dmove(a, b):
    root = os.path.dirname(a)
    subprocess.run(["docker", "run", "--rm", "-v", root + ":/r", helper, "sh", "-c",
                    'if [ -e "/r/$2" ]; then rmdir "/r/$2" || exit 3; fi; mv "/r/$1" "/r/$2"',
                    "sh", os.path.basename(a), os.path.basename(b)], check=True)
if data_old and data_new and data_old != data_new and os.path.isdir(data_old):
    if os.path.dirname(data_old) != os.path.dirname(data_new):
        sys.exit("the data directory would leave its root: " + data_old + " to " + data_new)
    print("moving the data directory to " + data_new, flush=True)
    try:
        dmove(data_old, data_new)
    except subprocess.CalledProcessError:
        sys.exit(data_new + " is already there with files in it: move it away first, or pick another name")
    moved = True
try:
    names = subprocess.run(["docker", "volume", "ls", "-q", "--filter", "label=com.docker.compose.project=" + old],
                           check=True, capture_output=True, text=True).stdout.split()
    have = set(subprocess.run(["docker", "volume", "ls", "-q"], check=True, capture_output=True, text=True).stdout.split())
    # Every target checked, then every volume copied, and only then the old
    # ones removed: one at a time, a failure on the second left the first
    # copied and removed, the instance back on an empty one.
    plan = []
    for v in sorted(names):
        key = v[len(old) + 1:] if v.startswith(old + "_") else v
        target = f"{new}_{key}" if v.startswith(old + "_") else v
        if target == v:
            continue
        if target in have:
            raise SystemExit(f"a volume called {target} is already on this node: remove it first, or pick another name")
        plan.append((v, key, target))
    made = []
    try:
        for v, key, target in plan:
            print(f"carrying the volume {v} to {target}", flush=True)
            subprocess.run(["docker", "volume", "create", "--label", "com.docker.compose.project=" + new,
                            "--label", "com.docker.compose.volume=" + key, target], check=True, capture_output=True)
            made.append(target)
            subprocess.run(["docker", "run", "--rm", "-v", f"{v}:/v:ro", "-v", f"{target}:/w", helper,
                            "sh", "-c", "cp -a /v/. /w/"], check=True)
    except BaseException:
        for target in made:
            print(f"taking off the copy {target}", flush=True)
            subprocess.run(["docker", "volume", "rm", target], check=False, capture_output=True)
        raise
    for v, _key, _target in plan:
        subprocess.run(["docker", "volume", "rm", v], check=True, capture_output=True)
except BaseException:
    if moved:
        print("putting the data directory back at " + data_old, flush=True)
        dmove(data_new, data_old)
    raise
print("renamed", flush=True)
"""

PROGRAMS = {"pack": PACK, "unpack": UNPACK, "rename": RENAME}
