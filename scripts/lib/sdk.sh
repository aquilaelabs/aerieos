#!/usr/bin/env bash
# The toolchain manager: everything behind `aerie toolchains` and the dashboard's Library and Installed page.
#
# Sourced by bb, which keeps the rest of the CLI. It is a file of its own
# because it is a third of that script and answers a question none of the rest
# of it asks: what can be installed here, what is installed, what upstream
# has, and how to put it there or take it away.
#
# The recipes are not in here either. config/toolchains.json holds every URL,
# branch, flag, argument and archive layout, lib/sdkmeta.py reads it, and what
# is left below is the five shapes those values are poured into plus the
# bookkeeping around them: where a thing lands, what it weighs, whether it is
# already there, and what to undo when an install dies half way.
#
# The primitives it stands on (sdk_root, sdk_have, sdk_find) are in
# common.sh, because a startup hook and `aerie status` need to know where the SDK
# root is without pulling in a toolchain manager to ask.

# aerie toolchains: the toolchains that are too big to live in the image.
#
# Everything here installs into the toolchain store root (a mapped share, or the home
# volume when there is none) and is symlinked or PATH-ed into place, so an
# image update never re-downloads it. The image carries only what is needed
# to bootstrap: sdkmanager, adb, and this command.
#
# Each recipe unpacks into its own directory under the root and is undone by
# deleting that directory: no system packages, nothing outside the root, so
# `aerie toolchains remove` is a plain rm and a container rebuild changes nothing.
SDK_TOOLCHAINS="android node jdk playwright flutter dotnet swift go rust zig"

# What `aerie toolchains check` and `aerie toolchains versions` answer for when asked for nothing
# in particular: the same catalog the dashboard renders, read from the file
# rather than repeated here, so adding a toolchain is one edit and not two that
# can drift. config/toolchains.json sits at the same place relative to this
# script in the image and in a checkout.
# Whether this file is AerieOS's own source tree's, and not an install's:
# the tree's Dockerfile and its tools/ are beside it (the controller's
# seams.py asks the same), which no image, no bare-metal install (it holds
# the Dockerfile and scripts/, unit tests and all, and none of tools/), no
# bundle a node fetches and no copy root keeps holds. It is where the file
# is, which nothing in an environment says. A job's seam, every one below
# that reads SDK_IN_TREE: what a test stands in for (a tool on its PATH,
# the files named below with each) is read only there, since a job's
# environment reaches this file.
SDK_IN_TREE=""
SDK_HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd -P)" || SDK_HERE=""
if [ -n "$SDK_HERE" ] && [ -f "${SDK_HERE}/../../Dockerfile" ] && [ -d "${SDK_HERE}/../../tools" ]; then
    SDK_IN_TREE=1
fi

# The tools a download is fetched, checked and unpacked with (curl,
# sha256sum and its kin, gpgv, tar, python3 for sdkmeta.py) and the ones
# the network is cut with (unshare, sudo), from the system's own folders
# and never from the caller's PATH: a pack's bin folder is ahead of the
# system's there for every job, and a sha256sum a pack shipped would check
# every install after it. A recipe's own steps keep the PATH they are
# handed. sdk_sys TOOL [ARG...] runs one; sdk_sys_path TOOL says where it is.
SDK_SYS_PATH="/usr/sbin:/usr/bin:/sbin:/bin"
case "$(uname -s 2>/dev/null)" in Darwin) SDK_SYS_PATH="/opt/homebrew/bin:/usr/local/bin:${SDK_SYS_PATH}" ;; esac
[ -z "$SDK_IN_TREE" ] || SDK_SYS_PATH="$PATH"
sdk_sys_path() { PATH="$SDK_SYS_PATH" type -P "$1"; }
# ...and started with none of the caller's environment but what a check and
# a download need: that PATH, where home and temporary files are, the
# language, and the machine's proxy. A pack's layout may set variables for
# every job, and one a checking tool reads at its start (PYTHONHOME,
# OPENSSL_CONF, GCONV_PATH, TAR_OPTIONS, GIT_DIR, CURL_HOME, SSL_CERT_FILE
# and their like) loads code into the check or points it somewhere else.
# A test's stand-ins read FAKE_* and AERIE_TOOLCHAINS_JSON, in the source tree
# alone. Git, the whole of a pinned commit's check and of a newest-version
# question, reads no configuration but the repository's own: a step of an
# earlier pack may write the account's ~/.gitconfig (a hooks folder that
# rewrites what a checkout left, while its commit still matches).
SDK_SYS_KEEP="HOME TMPDIR LANG LC_ALL TZ USER LOGNAME AERIE_SDK_CACHE_TTL http_proxy https_proxy no_proxy all_proxy HTTP_PROXY HTTPS_PROXY NO_PROXY ALL_PROXY"
SDK_SYS_GIT=(GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1)
# sdk_keep NAME...: KEEP becomes NAME=VALUE for each NAME this shell's
# environment sets, and, in the source tree alone, a test's stand-ins.
sdk_keep() {
    local n
    KEEP=()
    for n in "$@"; do
        [ -z "${!n+x}" ] || KEEP+=("$n=${!n}")
    done
    if [ -n "$SDK_IN_TREE" ]; then
        for n in $(compgen -e); do
            case "$n" in FAKE_*|AERIE_TOOLCHAINS_JSON) KEEP+=("$n=${!n}") ;; esac
        done
    fi
}
sdk_sys() {
    local tool envbin
    tool="$(sdk_sys_path "$1")" || { printf 'there is no %s among this system'\''s own tools\n' "$1" >&2; return 127; }
    envbin="$(sdk_sys_path env)" || { printf 'there is no env among this system'\''s own tools\n' >&2; return 127; }
    shift
    local -a KEEP
    # shellcheck disable=SC2086  # a list of names, split on purpose
    sdk_keep $SDK_SYS_KEEP
    "$envbin" -i "PATH=$SDK_SYS_PATH" "${KEEP[@]}" "${SDK_SYS_GIT[@]}" "$tool" "$@"
}

# The catalog, at the one place it sits relative to this file in both the
# image and a checkout. On a node the bundle may carry a second file beside
# it, the shipped rows with the vetted catalog's newer ones in their places
# (toolchains.catalog.json, which the controller adds): that one is read
# where it is there, and the shipped file stays as its release signed it.
sdk_meta_file() {
    local d="${AERIE_SCRIPTS:-$(dirname "$(readlink -f "$0")")}/../config"
    if [ -f "$d/toolchains.catalog.json" ]; then
        printf '%s' "$d/toolchains.catalog.json"
    else
        printf '%s' "$d/toolchains.json"
    fi
}

sdk_checkable() {
    local f names; f="$(sdk_meta_file)"
    [ -f "$f" ] || die "no toolchain catalog at ${f}: is this an older image?"
    # ...with the tool packs added beside it, through sdkmeta's reader.
    names="$(python3 -c 'import sys; sys.path.insert(0, sys.argv[2]); import sdkmeta
print(" ".join(r["name"] for r in sdkmeta.catalog_at(sys.argv[1])))' "$f" "$AERIE_LIB" 2>/dev/null)"
    # Empty means the file is there and unreadable, which is worth saying:
    # returning nothing quietly turns `aerie toolchains check` into a command that
    # succeeds and does nothing at all.
    [ -n "$names" ] || die "could not read the toolchain catalog at ${f}"
    printf '%s' "$names"
}

sdk_dir() { printf '%s/%s' "$(sdk_root)" "$1"; }

# Where sdkmanager is told the toolchain store root is, and it has to be TOLD.
#
# sdkmanager works <sdk> out from where it is installed, expecting to sit at
# <sdk>/cmdline-tools/latest/bin, and refuses rather than guessing when it
# cannot: "Could not determine SDK root". In this container it is there. On a
# node it is not: `aerie toolchains install android-tools` unpacks the tools into
# <store>/android-tools and links <store>/android/cmdline-tools/latest at
# them, and the wrapper resolves that link PHYSICALLY, landing outside the
# SDK tree entirely. ANDROID_HOME and ANDROID_SDK_ROOT are both set for the
# job and both ignored; measured on a node on 4 Sep, where the bare call
# refused and the same call with this flag listed the store.
#
# That is why `aerie toolchains install android:platform-tools` failed on a node with a
# message naming neither the toolchain nor the store, and why every android:*
# toolchain (and every system image) could not be installed there. So the
# root is passed on every call, and nothing here invokes sdkmanager without
# it. The flag lives in one function so the two forms below cannot drift.
# ANDROID_HOME when it is set, the store's android/ directory otherwise. On
# a node the agent sets ANDROID_HOME to that directory for every job and
# session; on the controller nothing sets it since the image stopped
# carrying /opt/android-sdk (10c), and the store is the only root there is;
# sdk_relink_android, which points an image-side SDK tree onto the share,
# finds no such tree and does nothing. One value, correct in both
# places, and sdkmanager never runs without it.
sdk_root_flag() { printf -- '--sdk_root=%s' "${ANDROID_HOME:-$(sdk_dir android)}"; }
# sdk_android [CMD...] sdkmanager ARG...: the android rows' installer, started
# as every row's step is (sdk_step), with JAVA_HOME, which it runs on, where
# this shell has one.
sdk_android() { sdk_step ${JAVA_HOME:+"JAVA_HOME=$JAVA_HOME"} "$@"; }
sdkmgr() {
    # Every install goes past the licenses first; see below for why that is
    # here rather than at each call site.
    if [ "${1:-}" = --install ]; then sdk_android_licenses; fi
    # Taking a package off needs no sdkmanager: without the command-line
    # tools (removed, or never installed) the trash bin on an Android row
    # could not remove it. Its directory is the
    # package; deleted directly.
    if [ "${1:-}" = --uninstall ] && ! sdk_store command -v sdkmanager >/dev/null 2>&1; then
        local root d
        root="${ANDROID_HOME:-$(sdk_dir android)}"
        d="$root/${2//;//}"
        case "$d" in */../*|*/..) die "not a package path: ${2:-}" ;; esac
        log "no sdkmanager here (the Android command-line tools are not installed): removing ${d} directly"
        rm -rf "${d:?}"
        return 0
    fi
    sdk_android sdkmanager "$(sdk_root_flag)" "$@"
}

# The android SDK licenses, once per toolchain store root.
#
# sdkmanager installs nothing into a root whose licenses have not been
# accepted, and the refusal names the package rather than the license. They
# are Google's terms, and a person accepts them: the Library names
# them, links them and asks before it queues the install, and the server
# keeps who accepted. The job that page queues then records that acceptance
# here, in the store, the way sdkmanager keeps it.
#
# Never a session's to accept: a Claude session that runs `aerie toolchains
# install android:...` on a store nobody has accepted the terms for is
# refused, and sent to the page, rather than accepting them for a person.
#
# Skipped when the directory is there: accepting is a JVM start, and a store
# that has been through this once does not need it again. If Google ships a
# new license the install refuses with sdkmanager's message, which at least
# names what to do.
sdk_android_licenses() {
    local root; root="${ANDROID_HOME:-$(sdk_dir android)}"
    [ ! -d "$root/licenses" ] || return 0
    [ -z "${CLAUDECODE:-}${AERIE_AGENT:-}" ] \
        || die "the Android SDK installs under Google's terms, which a person accepts: install it from the Library, which asks"
    log "recording the android SDK licenses accepted in the Library, for ${root}"
    mkdir -p "$root"
    # `yes` dies of SIGPIPE when sdkmanager stops reading. Expected, not a
    # failure; hence the || true inside the pipeline's first stage.
    (yes || true) | sdk_android sdkmanager "$(sdk_root_flag)" --licenses >/dev/null 2>&1 || true
}

# The PATH additions for whatever is installed, regenerated on demand rather
# than stored: an install or a removal changes it, and a stale file would
# point at a directory that is not there.
# The PATH and the variables every installed toolchain wants, generated from
# the catalog's `layout` rather than from a list here.
#
# There were three copies of this answer (these lines, and the agent's
# STORE_TOOLS and STORE_PATHS) that had to agree about where every toolchain
# lands. They drifted three times in one day: node/bin missing from one, the
# android-tools probe reading the wrong directory, the census disagreeing
# with the inventory. The catalog says it once now; the node is told at
# hello, and this reads the same field.
sdk_env_snippet() {
    local root d; root="$(sdk_root)"
    printf '# Generated by `aerie toolchains env`; do not edit, run the command instead.\n'
    SDK_ROOT="$root" python3 - "$(sdk_meta_file)" "$root" "$AERIE_LIB" <<'PY'
import os, shlex, sys
sys.path.insert(0, sys.argv[3])
import sdkmeta
# The tool packs beside the catalog are rows like any other.
rows = sdkmeta.catalog_at(sys.argv[1])
root = sys.argv[2]


def where(entry_dir, rel):
    if rel.startswith("root:"):
        return os.path.join(root, rel[5:])
    return os.path.join(root, entry_dir, rel) if rel else os.path.join(root, entry_dir)


for p in rows:
    lay = p.get("layout") or {}
    d = sdkmeta.layout_dir(p)
    # A path where it is there; `=VALUE`, the value itself, where
    # its row is installed and nowhere else: one a pack sets reaches no
    # shell on a machine that does not hold that pack.
    here = os.path.isdir(where(d, ""))
    for var, value in sdkmeta.layout_env(p, root):
        if here if str((lay.get("env") or {}).get(var)).startswith("=") else os.path.exists(value):
            print(f"export {var}={shlex.quote(value)}")
    for rel in (lay.get("bin") or []):
        path = where(d, rel)
        if os.path.isdir(path):
            print(f"export PATH={shlex.quote(path)}:\"$PATH\"")
PY
    # Flutter needs to be told where the Android SDK is when ANDROID_HOME is
    # not already in the environment of whatever spawned it.
    if sdk_find flutter >/dev/null && [ -n "${ANDROID_HOME:-}" ]; then
        printf 'export ANDROID_SDK_ROOT="%s"\n' "$ANDROID_HOME"
    fi
    if sdk_have "$root" tizen; then
        printf 'export PATH="%s/tizen/tools/ide/bin:%s/tizen/tools:$PATH"\n' "$root" "$root"
    fi
}

# Rewrite the file every shell sources, so a toolchain installed a minute ago
# is on PATH in the next terminal rather than after the next container
# restart. The startup hook writes the same file from the same generator;
# this is the other half: installs happen at runtime, and without it only
# boot would notice them.
# Where the generated env file lives. NOT in the toolchain store root, which is a share
# two machines mount at different paths: every line in it is absolute
# (/sdk/flutter/bin, RUSTUP_HOME=/sdk/rust/rustup), so a copy written here is
# wrong for the sandbox that mounts the same bytes at /mnt/SDK, and whichever
# machine generated it last won. It was the one piece of machine-specific
# data in a store that is otherwise identical for everybody, the operator's
# own test for what may be shared, and the only thing that failed it.
#
# The home volume instead: container-local, survives a restart, and
# regenerated on every boot and every install anyway.
sdk_env_file() {
    product_found "${BUILDER_HOME:-$HOME}/.cache" '{slug}/machine'
    printf '%s/sdk-env.sh' "$REPLY"
}

sdk_write_env() {
    local root file tmp
    root="$(sdk_root)"
    [ -d "$root" ] || return 0
    file="$(sdk_env_file)"
    mkdir -p "$(dirname "$file")" 2>/dev/null || return 0
    tmp="$file.new.$$"
    if sdk_env_snippet > "$tmp" 2>/dev/null; then
        mv -f "$tmp" "$file"
    else
        rm -f "$tmp"
    fi
}

# `aerie toolchains` answers for the store the project actually builds with.
#
# A project bound to a node compiles THERE (aerie build, aerie test, aerie run and
# aerie emu all go to it), so answering with this container's store told a
# session about a machine its project does not use. Worse on this box, where
# this toolchain store and the node's toolchain store are ONE store under two names
# (/sdk here through the host's user-share layer, /mnt/SDK there over NFS, the same
# store id): the two listings read like two machines' toolchains and were the
# same bytes.
#
# Read from the node's census rather than run as a job there: everything
# below is already in it, so this stays the instant command it has always
# been. `aerie toolchains --local` is this container's own store, and AERIE_NODE_TOOLCHAINS
# means we ARE the node, where local is the right answer.
#
# Only the bare status routes. `aerie toolchains versions|check|root|env` are
# what the dashboard shells out to for its own store, and a node's answer
# there would be a silent wrong one.
sdk_status() {
    if [ "${1:-}" != --local ] && [ -z "${AERIE_NODE_TOOLCHAINS:-}" ] && ! on_node; then
        local node; node="$(project_node 2>/dev/null)"
        if [ -n "$node" ] && sdk_status_node "$node"; then return 0; fi
        # No node: nothing installs on a controller (roadmap #26), so the
        # honest list is empty rather than this container's own store,
        # which holds the browsers its boot put there and is --local's.
        if [ -z "$node" ]; then
            log "this space has no node: toolchains are installed on a node (the Nodes page), and a space with none cannot compile here"
            log "aerie toolchains --local lists this container's own store: what its boot keeps for aerie capture shot, nothing to install"
            return 0
        fi
    fi
    sdk_status_local
}

# The project's node's store, from the census the agent last sent. Non-zero
# when there is nothing on record, so the caller falls back to the local
# listing: a node that has never dialed in has told us nothing, and inventing
# an inventory for it would be worse than showing this container's.
sdk_status_node() {
    local py; py="${AERIE_SCRIPTS:-$(dirname "$(readlink -f "$0")")}/dashboard/nodes.py"
    [ -f "$py" ] || return 1
    DASHBOARD_STATE="${DASHBOARD_STATE:-/config}" python3 - "$py" "$1" <<'NODESTAT'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("nodes", sys.argv[1])
nodes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nodes)
try:
    nodes.db.open_readonly(os.environ["DASHBOARD_STATE"])
    n = nodes.node(sys.argv[2])
except Exception:
    raise SystemExit(1) from None
rep = (n or {}).get("reported") or {}
store = (rep.get("stores") or {}).get("toolchains") or {}
if not n or not store.get("path"):
    raise SystemExit(1)


def gb(mb):
    return f"{mb / 1024:.0f}G" if mb < 1024 * 1024 else f"{mb / 1048576:.1f}T"


live = "" if n.get("live") else "  (quiet; this is its last census)"
print("== toolchain store root ==")
print(f"  {store['path']}  on {n['name']}, this project's node, "
      f"where its builds run{live}")
if store.get("free_mb"):
    print(f"  {'space':<14} {gb(store['free_mb'])} free")
print("\n== toolchains ==")
vers = rep.get("toolchain_versions") or {}
# The store listing is a listdir, so it carries things that are not
# toolchains: `android` is the SDK tree and has its own section below, and
# env.sh is the generated PATH snippet. Dotted names are already out.
top = [d for d in (rep.get("store_dirs") or {}).get("top") or []
       if not d.startswith(".") and d != "android" and "." not in d]
if not top:
    print("  (the node has not reported what its store holds yet)")
wide = max((len(d) for d in top), default=0)
for name in sorted(top):
    # "installed" where the node could not probe a version: `aerie toolchains versions`
    # runs there from a cached bundle, so a store written before any toolchain
    # job has directories and no versions. Present is still the answer.
    print(f"  {name:<{wide}}  {vers.get(name, 'installed')}")
print("\n== android packages ==")
andr = sorted(d for d in (rep.get("store_dirs") or {}).get("android") or []
              if not d.startswith("."))
print("  " + (", ".join(andr) if andr else "none"))
for im in rep.get("images") or []:
    avds = f"  (AVDs: {', '.join(im['avds'])})" if im.get("avds") else ""
    print(f"  {im.get('api', '?'):<24} {im.get('kind', '')} {im.get('abi', '')}{avds}")
print("\nthis container's own store: aerie toolchains --local")
NODESTAT
}

sdk_status_local() {
    local root; root="$(sdk_root)"
    printf '== toolchain store root ==\n'
    # Asked about the STORE, not this machine's directory inside it: the
    # mount is the share, and one scope down is never a mountpoint, so a
    # perfectly good share reported itself as the home volume.
    if is_mountpoint "$(sdk_store_root)"; then
        printf '  %s  (mapped share; outside the image, kept across updates)\n' "$root"
    else
        printf '  %s  (home volume; map a share to SDK_ROOT to keep SDKs off it)\n' "$root"
    fi
    # A root that is not there is said out loud rather than left to be
    # inferred from a list of nothing. SDK_ROOT is taken at its word and the
    # scope is appended to it, so pointing it at a store's SCOPED directory
    # resolves one level too deep and every toolchain reads as missing,
    # which looks exactly like an empty store and is not one.
    if [ ! -d "$root" ]; then
        printf '  %s\n' "this directory does not exist, so nothing below is installed here."
        case "$root" in
            */"$(sdk_scope)"/"$(sdk_scope)")
                printf '  %s\n' "SDK_ROOT names the store's $(sdk_scope) directory; it wants the store itself, one level up." ;;
            *)  printf '  %s\n' "SDK_ROOT is ${SDK_ROOT:-unset}; check it names the store, not a directory inside it." ;;
        esac
    fi
    # The root may not exist yet, so ask about the filesystem that will hold it.
    local probe="$root"; [ -d "$probe" ] || probe="$(dirname "$probe")"
    printf '  %-14s %s free\n' "space" "$(df -h "$probe" 2>/dev/null | awk 'NR==2{print $4}')"
    printf '\n== toolchains ==\n'
    # Paths, not sizes: `du` on these walks tens of GB (a system-image tree
    # alone took this command from instant to seven seconds), and the size of
    # a toolchain is a question for `du` on the day you ask it, not something
    # to pay for on every status.
    local t d unfinished tool
    unfinished="$(sdk_unfinished "$root")"
    for t in $SDK_TOOLCHAINS; do
        d="$(sdk_dir "$t")"
        # A folder with no tool in it is an install that did not finish, not
        # a toolchain: said, with the verb that clears it and installs again.
        tool="$(printf '%s\n' "$unfinished" | awk -F'\t' -v n="$t" '$1 == n { print $2; exit }')"
        if [ -n "$tool" ]; then
            printf '  %-11s not installed: %s holds no %s, an install that did not finish (aerie toolchains install %s clears it)\n' \
                "$t" "$d" "$tool" "$t"
            continue
        fi
        if [ "$t" = android ]; then
            # Android is the one that also lives in the image: the bootstrap
            # tools ship there, the packages are what moved out.
            # Asked of the STORE and not only of PATH: the tools can be
            # installed and unreachable, since a link left pointing at the
            # flat store the scope was moved out of takes the PATH entry with
            # it, while "no cmdline-tools" beside a store that has them
            # sends somebody to install what is already there.
            printf '  %-11s %s\n' android "$(
                if sdk_store command -v sdkmanager >/dev/null 2>&1; then
                    printf 'sdkmanager ready; packages in %s' "$d"
                elif [ -x "$d/cmdline-tools/latest/bin/sdkmanager" ]; then
                    printf 'cmdline-tools are in the store but not on PATH; packages in %s' "$d"
                else
                    echo 'no cmdline-tools'
                fi)"
            continue
        fi
        if d="$(sdk_find "$t")"; then
            printf '  %-11s %s%s%s\n' "$t" "$d" \
                "$([ "${d#"$root"}" = "$d" ] && printf ' (home volume, not the share)')" \
                "$(sdk_verified_said "$d")"
        else
            printf '  %-11s not installed (aerie toolchains install %s)\n' "$t" "$t"
        fi
    done
    # ...and every other toolchain of the catalog this store holds, with the
    # program it is used through. The list above is the build toolchains
    # by name; ffmpeg, the document readers or pytorch installed from the
    # Library were on PATH and in the store and missing from here,
    # so a session asking what this machine has was told they were not
    # (a session that went looking for PyTorch).
    local meta; meta="$(sdk_meta_file)"
    if [ -f "$meta" ]; then
        SDK_ROOT_NOW="$root" SDK_LISTED="$SDK_TOOLCHAINS android-tools" python3 - "$meta" "$AERIE_LIB" <<'PY' 2>/dev/null || true
import os, sys
sys.path.insert(0, sys.argv[2])
import sdkmeta
root, listed = os.environ["SDK_ROOT_NOW"], set(os.environ["SDK_LISTED"].split())
for t in sdkmeta.catalog_at(sys.argv[1]):
    name = t.get("name", "")
    if not name or ":" in name or name in listed:
        continue
    d = os.path.join(root, name)
    if not os.path.isdir(d):
        continue
    tool = (t.get("layout") or {}).get("tool") or ""
    run = os.path.basename(tool) if tool else ""
    print(f"  {name:<11} {d}" + (f"  (run as {run})" if run else ""))
PY
    fi
    printf '\n== android packages ==\n'
    if sdk_store command -v sdkmanager >/dev/null 2>&1; then
        sdkmgr --list_installed 2>/dev/null | sed -n '/^  /p' | head -20 \
            || printf '  (sdkmanager could not list them)\n'
    else
        printf '  cmdline-tools are missing from this image\n'
    fi
    sdk_builds_with "$(sdk_dir android)"
}

# Where the NVIDIA driver stands on this machine, in a line, or nothing
# with no NVIDIA card. The machine's and not the store's, so read
# here from sysfs and modinfo: which driver has the card, the version
# loaded, the version installed for this kernel, and the version of the
# libraries on the disk, which the machine's own upgrade can move past a
# module the running kernel keeps. AERIE_SYS_ROOT and AERIE_NVIDIA_LIBS
# (the folders its libraries are looked for in) are the tests'.
sdk_nvidia_libs() {
    local d f
    for d in ${AERIE_NVIDIA_LIBS:-/usr/lib/x86_64-linux-gnu /usr/lib/aarch64-linux-gnu /usr/lib64 /usr/lib}; do
        for f in "$d"/libnvidia-ml.so.[0-9]*.[0-9]*; do
            [ -f "$f" ] || continue
            printf '%s\n' "${f##*/libnvidia-ml.so.}"
            return 0
        done
    done
}
sdk_nvidia_line() {
    local sys="${AERIE_SYS_ROOT:-/sys}" dev bound="" card="" loaded="" inst="" m libs
    for dev in "$sys"/bus/pci/devices/*; do
        [ "$(cat "$dev/vendor" 2>/dev/null)" = 0x10de ] || continue
        case "$(cat "$dev/class" 2>/dev/null)" in 0x03*) ;; *) continue ;; esac
        card=1
        [ -L "$dev/driver" ] && bound="$(basename "$(readlink "$dev/driver")")"
        break
    done
    [ -n "$card" ] || return 0
    loaded="$(cat "$sys/module/nvidia/version" 2>/dev/null)"
    for m in modinfo /sbin/modinfo /usr/sbin/modinfo; do
        command -v "$m" >/dev/null 2>&1 || continue
        inst="$("$m" -F version nvidia 2>/dev/null | head -1)"
        break
    done
    if [ "$bound" = nvidia ] || [ -n "$loaded" ]; then
        if [ -z "$inst" ]; then echo "removed; it keeps the card until the machine restarts"
        elif [ -n "$loaded" ] && [ "$inst" != "$loaded" ]; then
            echo "$loaded running the card; $inst takes over when the machine restarts, and until then nothing new can compute on it"
        elif libs="$(sdk_nvidia_libs)" && [ -n "$loaded" ] && [ -n "$libs" ] && [ "$libs" != "$loaded" ]; then
            echo "$loaded running the card; $libs takes over when the machine restarts, and until then nothing new can compute on it"
        else echo "$inst, running the card: nvidia-smi says how much of its memory is free"
        fi
    elif [ -n "$inst" ]; then echo "$inst installed; it takes the card when the machine restarts"
    else echo "not installed: nouveau has the card; the operator installs the driver from the Library"
    fi
}

# Whether a container on this machine can be given the card, for `bb
# toolchains` beside the driver's line: the NVIDIA container toolkit by its
# own tool, which is on the machine and not the store. Nothing with no
# card. AERIE_SYS_ROOT is the tests'.
sdk_nvidia_container_line() {
    local sys="${AERIE_SYS_ROOT:-/sys}" dev card="" v
    for dev in "$sys"/bus/pci/devices/*; do
        [ "$(cat "$dev/vendor" 2>/dev/null)" = 0x10de ] || continue
        case "$(cat "$dev/class" 2>/dev/null)" in 0x03*) card=1; break ;; esac
    done
    [ -n "$card" ] || return 0
    if command -v nvidia-ctk >/dev/null 2>&1; then
        v="$(nvidia-ctk --version 2>/dev/null | sed -n 's/.*version \([^ ]*\).*/\1/p' | head -1)"
        echo "toolkit ${v:-installed}: a compose file reserves the card with deploy.resources.reservations.devices (driver: nvidia)"
    else
        echo "no container toolkit: a container here cannot reserve the card; the operator installs it from the Library"
    fi
}

# The names in a directory, one per line, or nothing: what the listings
# below read, without ls's word-splitting.
sdk_names_in() {
    [ -d "$1" ] || return 0
    find "$1" -mindepth 1 -maxdepth 1 -printf '%f\n' 2>/dev/null
}

# What a build here can use, said as a build reads it: the newest
# platform is the compileSdk ceiling, and a library that wants a newer one
# fails checkDebugAarMetadata before anything compiles; and what the Gradle
# cache already holds, since a build offline or in a hurry uses that. A
# session dug through platforms/ and ~/.gradle by hand for these, asked
# dl.google.com for versions, and hit the ceiling anyway.
# Read from the directories, never from sdkmanager or Gradle: a
# status is instant.
sdk_builds_with() {
    local sdk="$1" plats tools newest
    plats="$(sdk_names_in "$sdk/platforms" | sed -n 's/^android-//p' | sort -n | tr '\n' ' ')"
    plats="${plats% }"
    tools="$(sdk_names_in "$sdk/build-tools" | sort -V | tr '\n' ' ')"
    printf '\n== builds with ==\n'
    if [ -n "$plats" ]; then
        newest="${plats##* }"
        printf '  %-14s %s\n' platforms "$plats"
        printf '  %-14s %s\n' compileSdk "up to ${newest}: a library that wants a newer platform fails checkDebugAarMetadata; the operator adds one from the Library"
    else
        printf '  %-14s %s\n' platforms "none: nothing compiles here until the operator adds one from the Library"
    fi
    [ -n "$tools" ] && printf '  %-14s %s\n' build-tools "${tools% }"
    local nv; nv="$(sdk_nvidia_line)"
    [ -z "$nv" ] || printf '  %-14s %s\n' "nvidia driver" "$nv"
    nv="$(sdk_nvidia_container_line)"
    [ -z "$nv" ] || printf '  %-14s %s\n' "  containers" "$nv"
    local gh="${GRADLE_USER_HOME:-$HOME/.gradle}" m dists k v
    m="$gh/caches/modules-2/files-2.1"
    printf '  %-14s %s\n' "gradle cache" "$gh"
    dists="$(sdk_names_in "$gh/wrapper/dists" | sed -n 's/^gradle-\(.*\)-\(bin\|all\)$/\1/p' | sort -V | tr '\n' ' ')"
    [ -n "$dists" ] && printf '  %-14s %s\n' "  gradle" "${dists% } (wrapper distributions, no download)"
    if [ -d "$m" ]; then
        for k in "AGP:com.android.tools.build/gradle" "kotlin:org.jetbrains.kotlin/kotlin-gradle-plugin" \
                 "compose BOM:androidx.compose/compose-bom"; do
            v="$(sdk_names_in "$m/${k#*:}" | sort -V | tr '\n' ' ')"
            [ -n "$v" ] && printf '  %-14s %s\n' "  ${k%%:*}" "${v% }"
        done
    else
        printf '  %-14s %s\n' "  modules" "none cached yet: the first build fetches them"
    fi
    return 0
}

# sdk_fetch URL DEST: download with a progress line, into a temp file first.
# A download that stops receiving (under 1 kB/s for two minutes) fails
# rather than holding the job until its step's hour is up, and a server
# that never answers fails in thirty seconds; two retries for a blip.
sdk_fetch() {
    sdk_sys curl -fL --progress-bar --connect-timeout 30 --speed-limit 1024 --speed-time 120 \
        --retry 2 --retry-delay 5 -o "$2" "$1"
}

# sdkmanager --list is a network round trip wrapped in a JVM start, and a full
# check asks it once per android:* toolchain, six of them in the dashboard's
# catalog, which was six identical two-second waits.
#
# Cached in a file rather than a variable because every caller reads it inside
# $(...), where an assignment dies with the subshell; and shared between
# processes rather than kept per-run because the dashboard checks by running
# `aerie toolchains check <name>` once per toolchain, so a per-process memo would still
# have asked six times. Two minutes is long enough for one sweep to ask once
# and short enough that pressing "check for updates" again means what it says.
#
# /tmp is every account's, and the table read back is taken as sdkmanager's
# own, so the file lives in a directory of this account's: made 0700, and
# used only while it is a real directory this account owns that nobody else
# may read or write (sdk_cache_dir, the directory sdkmeta.py keeps its
# documents in). Where it is anything else nothing is kept, and sdkmanager
# is asked every time.
SDK_LIST_CACHE_TTL=120
sdk_cache_dir() {
    local d
    d="${TMPDIR:-/tmp}/bb-sdk-cache-$(id -u)" || return 1
    mkdir -m 700 "$d" 2>/dev/null || true
    [ -d "$d" ] && [ ! -L "$d" ] && [ -O "$d" ] || return 1
    case "$(stat -c %a "$d" 2>/dev/null || stat -f %Lp "$d" 2>/dev/null)" in 700) ;; *) return 1 ;; esac
    printf '%s\n' "$d"
}
sdk_android_list() {
    local f age
    if ! f="$(sdk_cache_dir)"; then
        sdk_android timeout 120 sdkmanager "$(sdk_root_flag)" --list 2>/dev/null
        return 0
    fi
    f="${f}/sdk-list.cache"
    if [ -s "$f" ]; then
        age=$(( $(date +%s) - $(stat -c %Y "$f" 2>/dev/null || echo 0) ))
        if [ "$age" -lt "$SDK_LIST_CACHE_TTL" ]; then cat "$f"; return 0; fi
    fi
    # Written aside and moved into place, so a reader never sees half a table,
    # and nothing is printed at all when sdkmanager cannot answer: a stale
    # snapshot would be a wrong answer to the one question this is asked for.
    # timeout cannot run a shell function, so this one names the binary
    # and takes the root from the same place sdkmgr does.
    if sdk_android timeout 120 sdkmanager "$(sdk_root_flag)" --list 2>/dev/null > "$f.$$"; then
        mv -f "$f.$$" "$f"; cat "$f"
    else
        rm -f "$f.$$"
    fi
}
# After anything that changes what is installed: the table is a statement
# about both halves, and the installed half just moved.
sdk_android_list_forget() { local d; d="$(sdk_cache_dir)" && rm -f "${d}/sdk-list.cache"; return 0; }

# The newest package sdkmanager offers for a bare name, as `id<TAB>version`.
# ndk and cmake ship as versioned ids (ndk;30.0.15729638) and a bare name
# installs nothing, so both the installer and the version check have to
# resolve one, from what the repository offers rather than from a table here
# that would go stale within a release. One function, so the version a row
# promises is by construction the one an install lands.
#
# Release candidates are skipped when anything stable is on offer: the NDK
# publishes them into the same channel, marked only in the version column
# ("30.0.15729638 rc2"), so sorting on the id alone would have installed one
# without ever saying so.
sdk_android_newest() {
    local pkg="$1" all stable
    # A platform is named by its level, and the newest level's base is what
    # a compileSdk names: platforms;android-37.0 for compileSdk 37 (Google
    # spells a level with its minor since 37). Its later minors (37.1, a
    # quarterly release) and the extension levels (36-ext19) are left to
    # be asked for by id, so "the newest platform" is one a build can use.
    all="$(sdk_android_list | sed -n '/Available Packages/,$p' \
           | awk -F'|' -v p="$pkg" '
               { id=$1; v=$2; gsub(/^ +| +$/,"",id); gsub(/^ +| +$/,"",v) }
               p == "platforms;android" && id ~ /^platforms;android-[0-9]+(\.0)?$/ { print id "\t" v; next }
               p != "platforms;android" && id ~ ("^" p "(;[0-9][^;]*)?$") { print id "\t" v }' | sort -V)"
    stable="$(printf '%s\n' "$all" | grep -viE '(rc|beta|alpha|preview)[0-9]*$' || true)"
    if [ -n "$stable" ]; then all="$stable"; fi
    printf '%s\n' "$all" | tail -1
}

# aerie toolchains check [NAME...]: what is installed, and whether it is current.
#
# One TSV line per toolchain: name, installed, latest, status. Every probe is
# bounded by a timeout (most of them reach the network, and a package list
# that hangs would take the dashboard's job with it), and a probe that cannot
# answer says "unknown" rather than guessing "current", because a wrong
# "current" is the one answer nobody would check.
#
# Upstream is asked for absent toolchains too. "What would this install" and
# "what is upstream" are the same question, and the row that has never been
# installed is exactly where somebody wants the answer before spending the
# gigabytes; those come back as `-  <version>  absent`.
sdk_check_one() {
    local what="$1" local_only="${2:-}" d inst="-" latest="-" status=unknown
    # local_only: answer "what is installed" without asking anybody. That
    # half is a directory read or a --version away, and it is what the
    # toolchain list wants on every draw; the other half is a round trip to a
    # different service per toolchain and belongs behind a button.
    #
    # A row its entry pins (a pinned download, a git source at a commit) has
    # the pinned version on offer and no other: its vendor is not asked
    # what is newest, so the probes below read what is installed and the
    # offer is the entry's (sdkmeta.py offer).
    local offer="" asked=""
    if [ -z "$local_only" ]; then
        offer="$(sdk_meta offer "$what" 2>/dev/null)" || offer=""
        [ -z "$offer" ] || local_only=pinned
    fi
    # Each case reads what is installed: the tool asked its own version.
    # What is newest is the row's own version resolver's word (below), as
    # an install asks it, so no vendor is named here twice.
    case "$what" in
        flutter)
            # A git clone: what is installed is the commit its HEAD is at.
            d="$(sdk_find flutter)" || d=""
            [ -z "$d" ] || inst="$(sdk_sys git -C "$d" rev-parse --short=8 HEAD 2>/dev/null || echo -)"
            ;;
        swift)
            d="$(sdk_find swift)" || d=""
            [ -z "$d" ] || inst="$("$d/usr/bin/swift" --version 2>/dev/null | sed -n 's/.*Swift version \([0-9.]*\).*/\1/p' | head -1)"
            ;;
        dotnet)
            d="$(sdk_find dotnet)" || d=""
            [ -z "$d" ] || inst="$("$d/dotnet" --list-sdks 2>/dev/null | tail -1 | awk '{print $1}')"
            # What is on offer is the version its entry pins (the offer,
            # below): nothing is asked of the vendor here.
            ;;
        go)
            d="$(sdk_find go)" || d=""
            [ -z "$d" ] || inst="$("$d/bin/go" version 2>/dev/null | awk '{print $3}')"
            ;;
        jdk)
            # java -version prints to STDERR, which is why the redirect is a
            # merge rather than a discard; read the other way this reported
            # every installed JDK as absent.
            d="$(sdk_find jdk)" || d=""
            [ -z "$d" ] || inst="$("$d/bin/java" -version 2>&1 | sed -n 's/.*version "\([^"]*\)".*/\1/p' | head -1)"
            ;;
        android-tools)
            # sdkmanager --version needs a JDK, so this reads the package file
            # the tools ship instead: no java, no subprocess, and an answer
            # even on a node whose JDK is not installed yet.
            # Where the SDK really keeps it first (<sdk>/cmdline-tools/latest
            # is both what the run step symlinks into and what a hand install
            # produces), then the unpack directory, which is where it sits
            # before that symlink exists. Reading only the second reported no
            # version at all for a node whose tools were put in by hand, while
            # the census beside it said android-sdk was present.
            local props=""
            for props in "$(sdk_dir android)/cmdline-tools/latest/source.properties" \
                         "$(sdk_dir android-tools)/cmdline-tools/source.properties"; do
                [ -f "$props" ] && break
                props=""
            done
            [ -z "$props" ] || inst="$(sed -n 's/^Pkg.Revision=//p' "$props" 2>/dev/null | head -1)"
            ;;
        node)
            d="$(sdk_find node)" || d=""
            [ -z "$d" ] || inst="$("$d/bin/node" --version 2>/dev/null | head -1)"
            ;;
        zig)
            d="$(sdk_find zig)" || d=""
            [ -z "$d" ] || inst="$("$d/zig" version 2>/dev/null | head -1)"
            ;;
        rust)
            d="$(sdk_find rust)" || d=""
            [ -z "$d" ] || inst="$(RUSTUP_HOME="$d/rustup" CARGO_HOME="$d/cargo" "$d/cargo/bin/rustc" --version 2>/dev/null | awk '{print $2}')"
            ;;
        playwright)
            # The module itself answers both halves (its dry run), so no
            # resolver is asked for it.
            asked=1
            d="$(sdk_find playwright)" || d=""
            # The module decides which browser revisions it wants; --dry-run
            # names the directories it would use, and names them whether or
            # not any of them exist. So one probe answers both shapes of the
            # question: for an installed set, every directory present means
            # current; for an absent one, the chromium revision it names is
            # what an install would land.
            local want missing=0 rev="" base
            [ -z "$d" ] || inst="$(basename "$(find "$d" -maxdepth 1 -name 'chromium-*' | head -1)" 2>/dev/null)"
            if [ -z "$local_only" ]; then
                for want in $(PATH="${SDK_STEP_PATH:-$PATH}" PLAYWRIGHT_BROWSERS_PATH="${d:-$(sdk_dir playwright)}" timeout 60 \
                              playwright install --dry-run chromium firefox webkit 2>/dev/null \
                              | sed -n 's/.*Install location: *//p'); do
                    base="$(basename "$want")"
                    case "$base" in chromium-*) rev="$base" ;; esac
                    [ -d "$want" ] || missing=1
                done
                if [ -z "$d" ]; then latest="${rev:--}"
                elif [ "$missing" = 1 ]; then latest="newer revisions"
                else latest="$inst"
                fi
            fi
            ;;
        android:*)
            # sdkmanager's repository answers both halves.
            asked=1
            local pkg="${what#android:}"
            # A versioned row (the NDK, CMake, build-tools, the SDK platform)
            # is a family of packages side by side, and a newer one is a new
            # package rather than an update to the one installed: so the
            # question is whether the newest the repository offers is on
            # the store, not whether sdkmanager lists a revision update
            # (which never showed platform 37 to a store holding 36).
            local vpkg; vpkg="$(sdk_meta field "$what" source.package 2>/dev/null)"
            if [ -n "$(sdk_meta field "$what" source.versioned 2>/dev/null)" ] && [ -n "$vpkg" ]; then
                local fam="${ANDROID_HOME:-/opt/android-sdk}/${vpkg%%;*}" newest nid
                inst="$(find "$fam/" -mindepth 1 -maxdepth 1 -type d ! -name '.*' -printf '%f\n' 2>/dev/null | sort -V | tail -1)"
                [ -n "$inst" ] || inst="-"
                if [ -z "$local_only" ]; then
                    newest="$(sdk_android_newest "$vpkg")"; nid="${newest%%	*}"
                    if [ -n "$nid" ]; then
                        latest="${nid#*;}"
                        if [ "$inst" = "-" ]; then status=absent
                        elif [ -d "$fam/${nid#*;}" ]; then status=current
                        else status=update; fi
                    fi
                fi
            else
            # Non-empty, not merely present: every one of these is a
            # symlink onto the store, and the store has a directory per
            # package kind whether or not anything was installed into it.
            # `-d` alone called an empty ndk directory "installed and
            # current", which is exactly the reassuring answer nobody
            # re-checks.
            d="${ANDROID_HOME:-/opt/android-sdk}/$pkg"
            if [ -d "$d" ] && [ -n "$(ls -A "$d" 2>/dev/null)" ]; then
                # Trimmed, not stripped of spaces: the version column
                # is where a release candidate says so ("30.0.15729638
                # rc2"), and squeezing it out hid that.
                inst="$(sdk_android timeout 120 sdkmanager "$(sdk_root_flag)" --list_installed 2>/dev/null \
                        | awk -F'|' -v p="$pkg" '$1 ~ "^ *"p"(;|  *$)" {v=$2; gsub(/^ +| +$/,"",v); print v; exit}')"
                [ -n "$inst" ] || inst="installed"
            fi
            if [ -z "$local_only" ] && [ "$inst" != "-" ]; then
                # sdkmanager prints an Available Updates table, and prints
                # nothing under it when there is nothing to do.
                if sdk_android_list | sed -n '/Available Updates/,$p' \
                   | grep -qE "^ *${pkg}(;|  *\|)"; then
                    latest="newer"; status=update
                else
                    latest="$inst"
                fi
            elif [ -z "$local_only" ]; then
                # Absent: whatever an install would resolve to, asked the
                # same way the installer asks.
                latest="$(sdk_android_newest "$pkg" | cut -f2)"
                [ -n "$latest" ] || latest="-"
            fi
            fi
            ;;
        *)
            # Any other row, a pack's among them, read from what its install
            # left: where it is, and a repository's commit; the digest its
            # download was held to is compared with its pin below. One whose
            # version nothing says is "installed", and only a pin decides
            # whether it is current. A name no row of the catalog has is
            # unknown.
            [ -n "$(sdk_meta field "$what" source.kind 2>/dev/null)" ] || { printf '%s\t-\t-\tunknown\n' "$what"; return 0; }
            d="$(sdk_find "$what")" || d=""
            if [ -n "$d" ]; then
                if [ "$(sdk_meta field "$what" source.kind 2>/dev/null)" = git ]; then
                    inst="$(sdk_sys git -c "safe.directory=$d" -C "$d" rev-parse --short=8 HEAD 2>/dev/null)" || inst=""
                fi
                case "$inst" in ""|-) inst=installed ;; esac
            fi
            ;;
    esac
    [ -n "$inst" ] || inst="-"
    if [ -z "$local_only" ] && [ -z "$asked" ]; then
        latest="$(sdk_meta resolve "$what" 2>/dev/null)" || latest=""
        latest="${latest%%$'\t'*}"
        [ -n "$latest" ] || latest="-"
    fi
    if [ -n "$offer" ]; then
        # Pinned: what is on offer is the pin. An installed copy that was
        # held to the same digest is that file, whatever each calls its
        # version; one with no such record is compared by version below.
        local_only=""
        local want="${offer#*$'\t'}" have=""
        latest="${offer%%$'\t'*}"
        [ -n "$latest" ] || latest="-"
        d="$(sdk_find "$what" 2>/dev/null)" || d=""
        [ -z "$d" ] || have="$(sdk_verified_digest "$d")"
        if [ "$inst" != "-" ] && [ -n "$want" ] && [ -n "$have" ]; then
            if [ "$have" = "$want" ]; then
                status=current
                # The pin's file: its version, where nothing else said one.
                [ "$inst" != installed ] || inst="$latest"
            # Another file than the pin's, and a later release than the pin
            # names: a copy installed when installs took the vendor's newest,
            # or under a pin that has since been moved back. Installing the
            # pin over it would be a step down, so it is not offered as an
            # update; it reads as current until the pin passes it.
            elif [ "$inst" != installed ] && sdk_vnewer "$inst" "$latest"; then status=current
            else status=update; fi
        fi
    fi
    # A local probe knows what is installed and nothing about what exists
    # elsewhere, so it must not answer the other question. "current" from a
    # directory listing would be a claim nobody checked.
    if [ -n "$local_only" ]; then
        if [ "$inst" = "-" ]; then
            printf '%s\t-\t-\tabsent\n' "$what"
        else
            printf '%s\t%s\t-\tlocal\n' "$what" "$inst"
        fi
        return 0
    fi
    if [ "$status" = unknown ]; then
        if [ "$inst" = "-" ]; then status=absent
        elif [ "$latest" = "-" ] || [ "$inst" = installed ]; then status=unknown
        # The same release written with and without its build (Temurin's
        # 21.0.12.1+1 against java's own 21.0.12.1) is the same release, and
        # so is one written with and without its trailing zero (Swift 6.4
        # as the compiler prints it against swift-6.4.0-RELEASE, the tag the
        # resolver reads: the row offered that update forever).
        elif [ "$(sdk_vnorm "${inst%%+*}")" = "$(sdk_vnorm "${latest%%+*}")" ]; then status=current
        else status=update
        fi
    fi
    # A fifth column: what the download weighs. Most recipes answer from their
    # own URL or a dry run; the android ones answer from sdkmanager's
    # repository index, which is keyed by package id, so the id is resolved
    # here, by the same code that would install it, rather than guessed at
    # from the index's newest entry.
    local dlid=""
    [ "$(sdk_meta field "$what" source.kind)" != sdkmanager ] || dlid="$(sdk_android_id "$what" 2>/dev/null)"
    printf '%s\t%s\t%s\t%s\t%s\n' "$what" "$inst" "$latest" "$status" \
        "$(sdk_meta size "$what" "$dlid" 2>/dev/null)"
}

# aerie toolchains versions: installed versions only, nothing asked of the network.
sdk_versions() {
    local names="$*"
    [ -n "$names" ] || names="$(sdk_checkable)"
    local n
    # Each row its own, as sdk_check's are: the first versioned
    # Android row on a machine with no SDK (find on a missing folder under
    # pipefail) ended the list after two rows, and the node's every other
    # version came from the census's summary, Swift's as the first 40
    # characters of its banner.
    for n in $names; do sdk_check_one "$n" local || true; done
}

# A version with its trailing zero components off (6.4.0 and 6.4 are one
# release), for the one comparison the check makes.
# sdk_vnewer A B: whether A names a later release than B, each read as the
# first run of dotted numbers in it (21.0.13.1 in java's own word, 21.0.13
# in jdk-21.0.13+9), compared number by number. False where either has
# none, or they are the same.
sdk_vnewer() {
    local a b
    a="$(printf '%s' "$1" | grep -oE '[0-9]+(\.[0-9]+)+' | head -1)"
    b="$(printf '%s' "$2" | grep -oE '[0-9]+(\.[0-9]+)+' | head -1)"
    [ -n "$a" ] && [ -n "$b" ] || return 1
    a="$(sdk_vnorm "$a")"; b="$(sdk_vnorm "$b")"
    [ "$a" != "$b" ] || return 1
    [ "$(printf '%s\n%s\n' "$a" "$b" | sort -V | tail -1)" = "$a" ]
}

sdk_vnorm() {
    local v="$1"
    while [ "${v%.0}" != "$v" ]; do v="${v%.0}"; done
    printf '%s' "$v"
}

sdk_check() {
    local names="$*"
    [ -n "$names" ] || names="$(sdk_checkable)"
    local n
    # Each recipe's answer is its own: one whose probe fails under set -e
    # (rust's grep finding no "stable" line in rustup's answer) ended the
    # run there, so every row after it went unasked and the node's check
    # job failed, exit 1 or git's 128, and was queued again. In an
    # || its probe runs to its row whatever one command in it says.
    #
    # Most rows ask a different service, and one after another the waits add
    # up to a minute and more on a full catalog. So the rows are asked
    # several at once, each writing its line to a file of its own, and
    # printed in the order asked. The android:* rows share one answer of
    # sdkmanager's, kept two minutes: they go one after another in a lane
    # of their own so it is asked once.
    local tmp i=0 lane="" at=0
    tmp="$(mktemp -d "${TMPDIR:-/tmp}/bb-check.XXXXXX" 2>/dev/null)" || tmp=""
    if [ -z "$tmp" ]; then
        for n in $names; do sdk_check_one "$n" || true; done
        return 0
    fi
    for n in $names; do
        i=$((i + 1))
        case "$n" in
            android:*) lane="$lane $i:$n" ;;
            *)  { sdk_check_one "$n" || true; } > "$tmp/$i" &
                at=$((at + 1))
                # SDK_CHECK_AT_ONCE rows at a time, a batch waited whole.
                [ "$at" -lt "${SDK_CHECK_AT_ONCE:-8}" ] || { wait; at=0; } ;;
        esac
    done
    local e
    for e in $lane; do { sdk_check_one "${e#*:}" || true; } > "$tmp/${e%%:*}"; done
    wait
    local k=1
    while [ "$k" -le "$i" ]; do
        [ ! -f "$tmp/$k" ] || { cat "$tmp/$k"; rm -f "$tmp/$k"; }
        k=$((k + 1))
    done
    rmdir "$tmp" 2>/dev/null || true
}

# aerie toolchains update NAME: bring an installed toolchain up to date, each the way
# its own tooling expects rather than by deleting and starting again.
sdk_update() {
    sdk_operator_only update "$@"
    local what="${1:-}" d
    # A row its entry pins updates to what the entry names now and by its
    # own recipe, held as an install is: never by a fetch of the vendor's
    # latest written here. One that cannot install over itself is taken off
    # first, as an install of it is.
    if [ -n "$what" ] && [ -n "$(sdk_meta offer "$what" 2>/dev/null)" ]; then
        d="$(sdk_find "$what")" || die "${what} is not installed"
        log "updating ${what} to what its entry pins"
        [ -z "$(sdk_meta field "$what" source.fresh_only)" ] || sdk_remove "$what"
        sdk_install "$what"
        return 0
    fi
    # What is left is a row with nothing on offer, whose version is what its
    # own tooling gives at the moment: playwright (the module's own
    # browsers) and the android packages (sdkmanager's, held by its
    # repository). flutter, dotnet and swift (the version its publisher's
    # signature holds) are rows with an offer and went above.
    case "$what" in
        playwright)
            # "Unpack the current thing": playwright fetches whatever
            # revisions the module now wants, leaving the old ones alone.
            sdk_install "$what"
            ;;
        android:*)
            sdk_store command -v sdkmanager >/dev/null 2>&1 || die "no sdkmanager here: every android:*
   toolchain installs through it, and it comes from android-tools. On a node, install
   Android command-line tools from the Library with that node picked; an android:*
   toolchain should bring it along, and if it did not then this store has a
   cmdline-tools directory with nothing in it, which is not the same thing."
            # A versioned row updates by installing the newest beside what is
            # there: a project pinned to the older one keeps building.
            if [ -n "$(sdk_meta field "$what" source.versioned 2>/dev/null)" ]; then
                sdk_install_android "$what"
                sdk_relink_android
                return 0
            fi
            log "updating ${what#android:}"
            sdkmgr --update
            ;;
        *) die "usage: aerie toolchains update NAME: a toolchain its entry pins, or playwright|android:<package>" ;;
    esac
}

# Installing an SDK is the operator's call, not a session's.
#
# CLAUDECODE is in the environment of anything a Claude session runs, and
# AERIE_AGENT in anything any coding agent's session runs (bb-tty's launcher),
# and both are absent from the dashboard's, which is the whole
# distinction: these are
# gigabytes on somebody else's disk, and the decision belongs to the person
# who pays for it. The CLAUDE.md template has always said "offer the command,
# do not run it". This is that rule with teeth.
#
# It is a guardrail, not a boundary: a session has a shell and could call
# sdkmanager directly. The point is to make the right thing easy and the
# wrong thing deliberate, and the message says exactly how to override it for
# the human who is holding the keyboard.
sdk_operator_only() {
    # On a node, into the node's store or not at all: a shell that names none
    # (one that is no login shell), or an account that may not write it, put
    # a gigabyte in its own home.
    if [ -z "${CLAUDECODE:-}${AERIE_AGENT:-}" ] && on_node; then
        [ -n "${SDK_ROOT:-}" ] || die "this shell does not know this node's toolchain store, so nothing was done. The Library does it with this node picked; typed here, it takes a login shell of the account sessions run as (su - NAME)"
        [ -w "$(sdk_root)" ] || [ -w "$(sdk_store_root)" ] \
            || die "$(id -un) may not write this node's toolchain store ($(sdk_root)), so nothing was done. The Library does it with this node picked"
    fi
    [ -n "${CLAUDECODE:-}${AERIE_AGENT:-}" ] || return 0
    die "installing SDKs is the operator's decision, and this is an agent's session.
Ask them to do it from the dashboard's Library, or to
run: aerie toolchains $*
If you ARE the operator at this keyboard: env -u CLAUDECODE -u AERIE_AGENT aerie toolchains $*"
}

# Put back any package directory sdkmanager turned into a real directory.
#
# It does not write through a symlink for every package: installing the
# emulator replaced ANDROID_HOME/emulator (a link onto the share) with a
# real directory, which put 821MB back inside the image layer where the next
# image update would throw it away and re-download it. Nothing warns about
# this; the directory simply stops being a link. Checked after every install,
# which is the only moment it can happen.

# sdkmanager records an operation in progress in <package>/.installer/, in a
# file naming a working directory under $ANDROID_HOME/.temp. That record
# outlives the operation: a container restart, or a package moved onto the
# share by relink, leaves it pointing at a directory that is gone, and every
# later install or uninstall of that package then fails with `"Uninstall
# Android Emulator v.37.1.11" failed` and exit 1 and nothing else. It cost an
# afternoon to find, because the failure names neither the file nor the path.
#
# Cleared only when what it names is really missing. A record pointing at a
# directory that exists means something genuinely is mid-flight, and that is
# the one case where sdkmanager is right to refuse.
sdk_android_pkg_dir() {
    printf '%s/%s' "${ANDROID_HOME:-/opt/android-sdk}" "$(printf '%s' "$1" | tr ';' '/')"
}
sdk_android_clear_stale_installer() {
    local dir data path
    dir="$(sdk_android_pkg_dir "$1")"
    data="$dir/.installer/.installData"
    [ -f "$data" ] || return 0
    path="$(sed -n 's/^path=//p' "$data" | head -1)"
    if [ -n "$path" ] && [ -e "$path" ]; then return 0; fi
    log "clearing stale installer state in ${dir}: it points at ${path:-nothing}, which is gone"
    rm -rf "${dir:?}/.installer"
}

sdk_relink_android() {
    local store sub src
    store="$(sdk_dir android)"
    # On a node the store IS the SDK home: ANDROID_HOME points at the store's
    # android/ directory and sdkmanager writes there directly, so there is no
    # image-side directory to point back at the share, and the moves below
    # would be a directory onto itself.
    [ "$(readlink -f "$store")" != "$(readlink -f "${ANDROID_HOME:-/opt/android-sdk}")" ] || return 0
    for sub in system-images platforms build-tools emulator ndk cmake \
               extras add-ons sources skins; do
        src="${ANDROID_HOME:-/opt/android-sdk}/$sub"
        if [ -L "$src" ]; then continue; fi           # already onto the store
        mkdir -p "$store"
        if [ -d "$src" ]; then
            log "relinking ${sub} onto the toolchain store: sdkmanager replaced the link"
            if [ -d "$store/$sub" ] && [ -z "$(ls -A "$store/$sub" 2>/dev/null)" ]; then
                rmdir "$store/$sub"
            fi
            if [ -e "$store/$sub" ]; then
                cp -a "$src/." "$store/$sub/" && rm -rf "$src"
            else
                mv "$src" "$store/$sub"
            fi
        elif [ ! -e "$src" ]; then
            # Gone entirely, which is what an uninstall leaves behind: the
            # package directory here IS the link, so sdkmanager deletes it.
            # Left missing, the next install would create a real directory in
            # its place and put gigabytes inside the image instead of on the
            # share, quietly, and only noticed at the next image update.
            log "restoring the ${sub} link: an uninstall removed it"
            mkdir -p "$store/$sub"
        else
            continue                                  # a file, not a package
        fi
        ln -sfn "$store/$sub" "$src"
    done
}

# What this run created, so that a failure can undo it.
#
# Every probe here calls a non-empty directory installed, which is precisely
# what a download interrupted half way leaves behind: the tab says installed,
# `aerie toolchains check` agrees, and the first thing to actually use it fails in some
# stranger way. Only ever set to a directory this run made: an install onto
# an existing one is a repair, and deleting what was already working because
# the repair failed would be worse than the failure.
SDK_PARTIAL=""
sdk_mark_partial() {
    local d="$1"
    if [ -L "$d" ]; then d="$(readlink -f "$d")"; fi
    if [ ! -d "$d" ] || [ -z "$(ls -A "$d" 2>/dev/null)" ]; then
        SDK_PARTIAL="$d"
        # ...and a marker beside it until the install has finished, which no
        # kill can leave unsaid: an Abort that cut the cleanup short left half
        # of flutter on the share, and a directory read as installed.
        # The agent does not list a directory with its
        # marker, and the next install clears what the marker names.
        mkdir -p "$(dirname "$d")" && : > "$(sdk_partial_marker "$d")"
    fi
}
sdk_partial_marker() { printf '%s/.bb-installing.%s' "$(dirname "$1")" "$(basename "$1")"; }
# A tool that cannot run from a network share says so in its entry
# (source.local_disk, a pack's install.local_disk: one sentence, why).
# Flutter's does: its tools take an exclusive lock on a file they only
# read, which an NFS share refuses, and its first run there retried for
# good. A node whose agent is root keeps such a toolchain on the node's own
# disk, mounted at its place in the store before this runs (the agent's
# toolchains.tc_place); anywhere else the install is refused here at once,
# with the entry's sentence. An entry that does not say it goes in the
# store like every other.
#
# sdk_share DIR: what the filesystem holding DIR is mounted as when that
# is a network share's (nfs4, cifs and their kin: sdkmeta.py SHARE_FS),
# and nothing for a disk of the machine's own.
sdk_share() { sdk_meta share "$1" 2>/dev/null || true; }
# sdk_share_said WHAT DIR: for a step of WHAT that ran out its time on a
# store that is a share, where its entry does not say local_disk: the line
# that tells whoever wrote the entry what to try.
sdk_share_said() {
    local share
    [ -z "$(sdk_meta field "$1" source.local_disk 2>/dev/null)" ] || return 0
    share="$(sdk_share "$2")"
    [ -z "$share" ] || warn "this toolchain store is a share (${share}): a tool that cannot run from one says local_disk in its entry, and a node then keeps it on its own disk"
}
# sdk_placed DIR: DIR is a folder of the node's own disk mounted at a
# toolchain's place in the store. What is in it is the toolchain's and goes
# with it; the folder itself is the agent's to take away.
sdk_placed() { [ -d "$1" ] && is_mountpoint "$1"; }
# sdk_clear_dir DIR: DIR gone, or emptied where it is a mount, which no
# rm takes away.
sdk_clear_dir() {
    local d="$1"
    if sdk_placed "$d"; then
        find "$d" -mindepth 1 -maxdepth 1 -exec rm -rf {} +
    else
        rm -rf "${d:?}"
    fi
}
# What an interrupted install left: its directory and its marker, cleared
# before this one begins, so a half toolchain is never mistaken for a whole one.
sdk_clear_interrupted() {
    local d="$1" m
    m="$(sdk_partial_marker "$d")"
    [ -e "$m" ] || return 0
    warn "an earlier install of $(basename "$d") did not finish; clearing what it left in ${d}"
    sdk_clear_dir "$d"
    rm -f "$m"
}
# ...and a directory without the tool its layout runs, which an install cut
# short before the marker existed left behind: half of flutter with no
# bin/flutter, listed as installed until the census asked for the tool, and
# then refused by a fresh-only install as "already installed" (diagnostics
# #124). Nothing in it can run, so nothing in it is kept.
# sdk_unfinished [ROOT]: every toolchain whose folder is in the store and
# holds no tool its layout runs, a line each of NAME, a tab and the tool: the
# same test as sdk_clear_toolless, asked of the whole catalog at once, for
# the status to say an install did not finish where it listed such a folder
# as installed (a JDK left as lib/ alone by an update that stopped).
sdk_unfinished() {
    local meta root="${1:-}"
    meta="$(sdk_meta_file)"
    [ -n "$root" ] || root="$(sdk_root)"
    [ -f "$meta" ] || return 0
    python3 - "$meta" "$AERIE_LIB" "$root" <<'PY' 2>/dev/null || true
import os, sys
sys.path.insert(0, sys.argv[2])
import sdkmeta
for t in sdkmeta.catalog_at(sys.argv[1]):
    name, lay = t.get("name", ""), t.get("layout") if isinstance(t.get("layout"), dict) else {}
    tool = lay.get("tool") or ""
    if not name or ":" in name or not tool or tool.startswith("root:") or lay.get("needs"):
        continue
    d = os.path.join(sys.argv[3], name)
    try:
        held = os.path.isdir(d) and bool(os.listdir(d))
    except OSError:
        held = False
    if held and not os.path.exists(os.path.join(d, tool)):
        print(f"{name}\t{tool}")
PY
}
sdk_clear_toolless() {
    local what="$1" d="$2" tool
    [ -d "$d" ] && [ -n "$(ls -A "$d" 2>/dev/null)" ] || return 0
    # A layout that names `needs` is filled in by its recipe (playwright's
    # module beside the browsers it keeps), so it is not this one's to clear.
    [ -z "$(sdk_meta field "$what" layout.needs 2>/dev/null)" ] || return 0
    tool="$(sdk_meta field "$what" layout.tool 2>/dev/null)" || tool=""
    case "$tool" in ""|root:*) return 0 ;; esac
    [ ! -e "$d/$tool" ] || return 0
    warn "${what} at ${d} has no ${tool}: an earlier install did not finish; clearing what it left"
    sdk_clear_dir "$d"
}
# Interrupted rather than failed: the dashboard's Abort sends the whole
# process group a TERM, so the download dies with it. Handled explicitly
# because bash runs its EXIT trap on a signal with $? still zero: the
# cleanup would look at that and conclude nothing had gone wrong, leaving a
# half-unpacked toolchain behind.
sdk_install_aborted() {
    trap - EXIT
    if [ -n "${SDK_PARTIAL:-}" ]; then
        warn "aborted; removing the partial ${SDK_PARTIAL}"
        sdk_clear_dir "$SDK_PARTIAL" && rm -f "$(sdk_partial_marker "$SDK_PARTIAL")"
        SDK_PARTIAL=""
    else
        warn "aborted"
    fi
    exit 143
}

sdk_install_cleanup() {
    local rc=$?
    if [ "$rc" = 0 ] || [ -z "${SDK_PARTIAL:-}" ]; then return 0; fi
    warn "install failed (exit ${rc}); removing the partial ${SDK_PARTIAL}"
    sdk_clear_dir "$SDK_PARTIAL" && rm -f "$(sdk_partial_marker "$SDK_PARTIAL")"
    SDK_PARTIAL=""
    # Android packages leave a record of the operation behind as well, and a
    # stale one blocks every later install and uninstall of that package.
    sdk_relink_android >/dev/null 2>&1 || true
}

# ---------------------------------------------------------------------------
# Installing, from the catalog.
#
# Every URL, branch, flag, archive layout and environment variable lives in
# config/toolchains.json; what is left here is the five shapes those values are
# poured into. A toolchain that fits one of them is a data edit and nothing else.
#
# The shapes stay code because they are genuinely different jobs: a shallow
# clone the tool then updates in place, a tarball with a version in its top
# directory, a vendor installer that wants its own arguments, a tool already in
# the image pointed at a new directory, and sdkmanager, which resolves its own
# package ids. A table that could express all five would be a language.
SDK_META="${AERIE_SCRIPTS:-$(dirname "$(readlink -f "$0")")}/lib/sdkmeta.py"
# sdk_step [NAME=VALUE...] CMD [ARG...]: a recipe's step, started by the
# system's own env with none of the caller's environment but what a check
# keeps (SDK_SYS_KEEP), the PATH it is handed (the store's toolchains on
# it) and AERIE_LIB (where a row's step finds a helper beside bb), and then
# the step's own variables: its row's layout and its own env (sdk_row_env).
# A pack's layout may set variables for every job, and one an installer
# reads (a download host, a package registry, a check switched off) would
# steer every other row's install that runs after it. What stands in front
# of the step (the cut) is no name a pack's bin folder answers to.
# SDK_STEP_KEEP are those names; sdk_step_env makes STEP_ENV the words.
# The PATH is the one the entry verb was handed (SDK_STEP_PATH, sdk_entry),
# where the shell running sdk.sh has the system's own.
SDK_STEP_KEEP="AERIE_LIB $SDK_SYS_KEEP"
# ...and the library's place under the name a pack written before reads it
# by (the table's handed list): a pinned manifest's step is not rewritten.
for _old in ${PRODUCT_HANDED_VARIABLES:-}; do
    product_today "$_old"
    [ "$REPLY" != AERIE_LIB ] || SDK_STEP_KEEP="$_old $SDK_STEP_KEEP"
done
unset _old
sdk_step_env() {
    local en
    product_mirror
    en="$(sdk_sys_path env)" || { printf 'there is no env among this system'\''s own tools\n' >&2; return 127; }
    local -a KEEP
    # shellcheck disable=SC2086  # a list of names, split on purpose
    sdk_keep $SDK_STEP_KEEP
    STEP_ENV=("$en" -i "PATH=${SDK_STEP_PATH:-$PATH}" "${KEEP[@]}")
}
# sdk_entry FUNCTION [ARG...]: a verb of aerie toolchains or aerie emu run
# with the system's own folders for its PATH (SDK_SYS_PATH), so each tool
# sdk.sh calls by name itself (mkdir, rm, mv, cp, find, sed, timeout and the
# rest, beside the ones sdk_sys already runs) is the system's: on the
# caller's PATH a pack's bin folder stands ahead of /usr/bin for every job.
# The caller's PATH is kept as SDK_STEP_PATH, which a
# recipe's step is handed (sdk_step_env) and the store's own tools are found
# on (sdk_store), so a step sees what it saw before: the official recipes
# run npm from the node pack. aerie sources this file for every verb, so the
# PATH is narrowed here, for these verbs alone, and not at its top. It is
# exported, so the catalog's own dry run of a store tool (sdkmeta's
# command-urls: playwright install --dry-run) finds the tool there too.
sdk_entry() {
    local -x SDK_STEP_PATH="${SDK_STEP_PATH:-$PATH}"
    local PATH="$SDK_SYS_PATH"
    "$@"
}
# sdk_store CMD [ARG...]: a tool the store holds rather than the system
# (sdkmanager, playwright), found on the PATH a step is handed.
sdk_store() { PATH="${SDK_STEP_PATH:-$PATH}" "$@"; }
sdk_step() {
    local -a STEP_ENV
    sdk_step_env || return 127
    "${STEP_ENV[@]}" "$@"
}
# sdk_row_env WHAT DIR SOURCE: ROW_ENV becomes what a step of the row WHAT
# installed in DIR is started with of its own: its layout's variables (what
# every job has where it is installed, sdkmeta.py layout_env), then SOURCE's
# (source.env, a step's then.N.env), which win where both name one.
sdk_row_env() {
    local -a lay own
    sdk_meta_into lay layout_env "$1" "root=$(sdk_root)"
    sdk_meta_into own env "$1" "$3" "dir=$2"
    ROW_ENV=("${lay[@]}" "${own[@]}")
}
# sdk_said_by TOOL TEXT: what a checking tool said, a line of the log each,
# before the one sentence a refusal is: a key's fingerprint and the tool's
# own words are the log's, never the job's failure line.
sdk_said_by() {
    local ln
    while IFS= read -r ln; do
        [ -z "$ln" ] || log "${1}: ${ln#"${1}": }"
    done <<< "$2"
}
sdk_meta() { sdk_sys python3 "$SDK_META" "$@"; }

# Read a NUL-separated list from the catalog into an array named by $1.
sdk_meta_into() {
    local -n _out="$1"; shift
    _out=()
    while IFS= read -r -d '' item; do _out+=("$item"); done < <(sdk_meta "$@")
}

# `aerie toolchains plan NAME`: what an install would do, without doing any of it.
#
# The recipes are data, and data can be wrong in ways that only show up three
# gigabytes into a download. This asks every upstream what it currently offers
# and prints the commands, so a catalog edit can be checked before it is
# trusted.
sdk_plan() {
    local what="${1:-}" d kind url version rest
    [ -n "$what" ] || die "usage: aerie toolchains plan <toolchain>"
    kind="$(sdk_meta field "$what" source.kind 2>/dev/null)" || kind=""
    [ -n "$kind" ] || { sdk_image_flavor "$what" >/dev/null && kind=sdkmanager; }
    [ -n "$kind" ] || case "$what" in android:*\;*) kind=sdkmanager ;; esac
    [ -n "$kind" ] || die "no source in the catalog for ${what}"
    d="$(sdk_dir "${what#android:}")"
    case "$what" in android:*) d="$(sdk_dir android)" ;; esac
    printf 'toolchain %s\n' "$what"
    printf 'kind      %s\n' "$kind"
    printf 'directory %s\n' "$d"
    if [ "$kind" = sdkmanager ]; then
        local pkg; pkg="$(sdk_android_id "$what")" || pkg="(cannot resolve; is sdkmanager here?)"
        printf 'sdkmanager %s --install %s\n' "$(sdk_root_flag)" "$pkg"
        return 0
    fi
    rest="$(sdk_meta resolve "$what")"
    version="${rest%%	*}"; url="${rest#*	}"
    [ -z "$version" ] || printf 'version   %s\n' "$version"
    [ -z "$url" ] || printf 'url       %s\n' "$url"
    # The machine's packages the recipe needs, installed by the agent on a
    # node it administers and by hand anywhere else, so the plan says them.
    local -a sysapt sysdnf
    sdk_meta_into sysapt argv "$what" system.apt 2>/dev/null || sysapt=()
    [ "${#sysapt[@]}" = 0 ] || printf 'system    apt: %s\n' "${sysapt[*]}"
    sdk_meta_into sysdnf argv "$what" system.dnf 2>/dev/null || sysdnf=()
    [ "${#sysdnf[@]}" = 0 ] || printf 'system    dnf: %s\n' "${sysdnf[*]}"
    local -a cmd
    sdk_meta_into cmd argv "$what" source.run "dir=$d" "version=$version" "script=<downloaded>"
    [ "${#cmd[@]}" = 0 ] || printf 'run       %s\n' "${cmd[*]}"
    sdk_meta_into cmd argv "$what" source.verify "dir=$d" "version=$version"
    [ "${#cmd[@]}" = 0 ] || printf 'verify    %s\n' "${cmd[*]}"
}

# The android package id an install would resolve to: a bare name, a versioned
# one, or the newest image of a flavor.
# flavor -> the sdkmanager id prefix, out of the catalog's android_images
# section. Empty when the name is not one of them. One section rather than a
# catalog row per flavor, because a row can only ever name the newest level;
# every caller that wants an image id asks this, never a row.
sdk_image_flavor() {
    local want="${1#android:}" name abi rest
    case "$want" in
        # The short names the CLI has always taken, and the section's own keys.
        tv) want=android-tv ;; wear) want=android-wear ;;
        playstore) want=google_apis_playstore ;;
    esac
    while IFS=$'\t' read -r name abi rest; do
        [ "$name" = "$want" ] || continue
        printf '%s\t%s' "$name" "$abi"
        return 0
    done < <(sdk_meta flavors 2>/dev/null)
    return 1
}

sdk_android_id() {
    local pkg="${1#android:}" kind
    # A full sdkmanager id, the shape `aerie emu images` prints. No catalog row
    # names one, because which images exist is not a fixed list, so the id is
    # its own answer.
    case "$1" in android:*\;*) printf '%s' "$pkg"; return 0 ;; esac
    local abi rest
    if rest="$(sdk_image_flavor "$1")"; then
        kind="${rest%%	*}"; abi="${rest#*	}"
        # The newest plain API level of that flavor. From the catalog's index
        # rather than sdkmanager's listing: same answer, no round trip through
        # a thousand rows, and the sizes come along for free.
        sdk_meta images 2>/dev/null | cut -f1 \
            | grep -E "^system-images;android-[0-9]+;${kind};${abi}$" | sort -V | tail -1
        return 0
    fi
    pkg="$(sdk_meta field "$1" source.package)"
    if [ -n "$(sdk_meta field "$1" source.versioned)" ]; then
        sdk_android_newest "$pkg" | cut -f1
    else
        printf '%s' "$pkg"
    fi
}

sdk_install_android() {
    local what="$1" pkg
    sdk_store command -v sdkmanager >/dev/null 2>&1 || die "no sdkmanager here: every android:*
   toolchain installs through it, and it comes from android-tools. On a node, install
   Android command-line tools from the Library with that node picked; an android:*
   toolchain should bring it along, and if it did not then this store has a
   cmdline-tools directory with nothing in it, which is not the same thing."
    pkg="$(sdk_android_id "$what")"
    [ -n "$pkg" ] || die "could not find a ${what#android:} package to install"
    log "installing ${pkg} into $(sdk_dir android)"
    # sdkmanager is the installer here, and downloads the package by
    # itself: said in the row's own sentence where it has one (an id with no
    # row of its own has none to say).
    local online
    online="$(sdk_meta field "$what" source.online 2>/dev/null)" || online=""
    [ -z "$online" ] || log "${what} keeps the network, as its entry says: ${online}"
    sdk_android_clear_stale_installer "$pkg"
    sdk_mark_partial "$(sdk_android_pkg_dir "$pkg")"
    sdkmgr --install "$pkg"
    sdk_android_list_forget
    sdk_relink_android
}

# sdk_verified_said DIR: how the toolchain in DIR was checked when it was
# installed, as a few words after its row: "; checked: sha256 matched
# go.dev's download index", "; not checked: why", nothing for one installed
# before AerieOS checked.
sdk_verified_said() {
    local f="$1/.bb-verified" algo rest
    [ -r "$f" ] || return 0
    IFS=$'\t' read -r algo rest < "$f" || return 0
    case "$algo" in
        none) printf '; not checked: %s' "$rest" ;;
        sha1|sha256|sha512) printf '; checked: %s matched %s' "$algo" "${rest#*$'\t'}" ;;
        gpg) printf '; checked: %s' "${rest#*$'\t'}" ;;
    esac
}

# sdk_verified_digest DIR: the sha256 the toolchain in DIR was held to when
# it was installed, or nothing where it was held to none (.bb-verified).
sdk_verified_digest() {
    local f="$1/.bb-verified" algo want rest
    [ -r "$f" ] || return 0
    IFS=$'\t' read -r algo want rest < "$f" || return 0
    [ "$algo" != sha256 ] || printf '%s' "$want"
}

# sdk_verify_download WHAT FILE URL VERSION DIR: the download held to what
# its publisher says it is, before anything unpacks or runs it: the
# catalog row's source.checksum, answered by sdkmeta.py. A mismatch removes
# the file and stops the install in one line, each digest on a line of its
# own before it. A row whose publisher
# states nothing says so on the install, and DIR keeps how it was checked
# (.bb-verified), which the Installed page reads.
sdk_verify_download() {
    local what="$1" file="$2" url="$3" version="$4" d="$5" said algo want where got
    said="$(sdk_meta checksum "$what" "$url" "$version")" \
        || { rm -f "$file"; die "could not learn what ${what}'s download should be: ${said:-no answer}"; }
    algo="${said%%$'\t'*}"; said="${said#*$'\t'}"; want="${said%%$'\t'*}"; where="${said#*$'\t'}"
    if [ "$algo" = gpg ]; then
        # The publisher signs the download itself (Swift): its signature
        # checked with the publisher's keys the row carries, or the ones
        # shipped beside the catalog under that name.
        # The keys made into a keyring for this one check, in a directory
        # of its own that goes with it: never one found from a run before.
        local sig keyring signer kd
        kd="$(mktemp -d "${TMPDIR:-/tmp}/bb-sig.XXXXXX")" || { rm -f "$file"; die "${what}: no place to check its signature in"; }
        sig="${kd}/sig"
        sdk_fetch "$want" "$sig" >/dev/null 2>&1 || { rm -rf "$file" "$kd"; die "could not fetch ${what}'s signature (${want})"; }
        keyring="$(sdk_meta keyring "$where" "$what" "$kd")" || { rm -rf "$file" "$kd"; die "${what}: no keys to check its signature with"; }
        if ! signer="$(sdk_sys gpgv --keyring "$keyring" "$sig" "$file" 2>&1)"; then
            rm -rf "$file" "$kd"
            sdk_said_by gpgv "$signer"
            die "${what}'s download does not carry its publisher's signature: nothing was installed"
        fi
        rm -rf "$kd"
        signer="$(printf '%s' "$signer" | sed -n 's/.*Good signature from "\([^"]*\)".*/\1/p' | head -1)"
        [ -n "$signer" ] || signer="a key of its publisher"
        log "verified: signed by ${signer}"
        SDK_OWN_HELD="$d"
        printf 'gpg\t\tsigned by %s\n' "$signer" > "$d/.bb-verified" 2>/dev/null || true
        return 0
    fi
    if [ "$algo" = none ]; then
        log "not verified: ${where}"
        SDK_OWN_HELD="$d"
        printf 'none\t%s\n' "$where" > "$d/.bb-verified" 2>/dev/null || true
        return 0
    fi
    case "$algo" in sha1|sha256|sha512) ;; *) rm -f "$file"; die "${what}: unknown checksum kind ${algo}" ;; esac
    # The digest, the first word of what the system's tool said: cut by
    # the shell itself, so no tool a pack put on PATH stands between them.
    got="$(sdk_sys "${algo}sum" "$file")" || got=""
    got="${got%% *}"
    if [ "$got" != "$want" ]; then
        rm -f "$file"
        # What was wrong in one line, last; each digest on a line of its
        # own before it, for whoever compares them.
        log "${algo} of what arrived: ${got}"
        log "${algo} expected: ${want}"
        die "${what}'s download is not what ${where} says it is: nothing was installed"
    fi
    log "verified: ${algo} matches ${where}"
    SDK_OWN_HELD="$d"
    printf '%s\t%s\t%s\n' "$algo" "$want" "$where" > "$d/.bb-verified" 2>/dev/null || true
}

# Fetch source.url into the directory, unpacking it there. `strip` drops the
# tarball's top directory, which is named for the release and would otherwise
# pin the version into every PATH that points at it.
sdk_install_tarball() {
    local what="$1" d rest version url strip tmp
    d="$(sdk_dir "$what")"
    sdk_mark_partial "$d"
    [ -z "$(sdk_meta field "$what" source.fresh_only)" ] || [ ! -d "$d" ] \
        || die "${what} is already installed at ${d} (aerie toolchains remove ${what} first)"
    rest="$(sdk_meta resolve "$what")"
    version="${rest%%	*}"; url="${rest#*	}"
    [ -n "$url" ] || die "could not resolve a download URL for ${what}"
    strip="$(sdk_meta field "$what" source.strip)"; strip="${strip:-0}"
    log "installing ${what}${version:+ }${version} into ${d}"
    mkdir -p "$d"
    tmp="$(mktemp "${TMPDIR:-/tmp}/bb-${what}.XXXXXX")"
    sdk_fetch "$url" "$tmp" || { rm -f "$tmp"; die "could not download ${url}"; }
    sdk_verify_download "$what" "$tmp" "$url" "$version" "$d"
    # -a: tar picks the decompressor from the file, so the catalog does not
    # have to say whether a release ships .gz or .xz this year.
    sdk_sys tar -xaf "$tmp" -C "$d" --strip-components="$strip" || { rm -f "$tmp"; die "could not unpack ${url}"; }
    rm -f "$tmp"
    # Unpacking is AerieOS's own; nothing of the entry has run yet. What it
    # declares it downloads besides is fetched and checked here, and its
    # follow-up steps and its verify then run as it declares (sdk_declared).
    sdk_declared "$what" "$d"
    sdk_install_steps "$what" "$d"
    sdk_install_verify "$what" "$d" "$version"
    sdk_declared_done "$what" "$d" "$(sdk_verified_digest "$d")"
}

# Fetch an installer and run it. The URL here is a script, not the payload;
# it goes and gets that itself, with the arguments the catalog gives.
sdk_install_script() {
    local what="$1" d url tmp tmpdir rest version=""
    d="$(sdk_dir "$what")"
    sdk_mark_partial "$d"
    [ -z "$(sdk_meta field "$what" source.fresh_only)" ] || [ ! -d "$d" ] \
        || die "${what} is already installed at ${d} (aerie toolchains remove ${what} first)"
    url="$(sdk_meta field "$what" source.url)"
    [ -n "$url" ] || die "no installer URL in the catalog for ${what}"
    # A pinned installer is the version its pin names, which its address
    # may carry: resolved as a tarball's is, with nobody asked.
    if [ "$(sdk_meta field "$what" source.checksum.from)" = pin ]; then
        rest="$(sdk_meta resolve "$what")"
        version="${rest%%	*}"; url="${rest#*	}"
        [ -n "$url" ] || die "could not resolve a download URL for ${what}"
    fi
    log "installing ${what}${version:+ }${version} into ${d}"
    mkdir -p "$d"
    # Kept under the name upstream gave it, in a directory of its own.
    # rustup-init decides what it is by the name it was invoked as: downloaded
    # as bb-rust.XXXXXX it refused with "unknown proxy name: 'bb-rust'", having
    # taken its own filename for an instruction. An installer's name is part of
    # its interface, so it keeps the one from the URL.
    tmpdir="$(mktemp -d "${TMPDIR:-/tmp}/bb-${what}.XXXXXX")"
    tmp="$tmpdir/$(basename "${url%%\?*}")"
    sdk_fetch "$url" "$tmp" || { rm -rf "$tmpdir"; die "could not download ${url}"; }
    sdk_verify_download "$what" "$tmp" "$url" "$version" "$d"
    [ -z "$(sdk_meta field "$what" source.chmod)" ] || chmod +x "$tmp"
    local -a cmd ROW_ENV
    sdk_meta_into cmd argv "$what" source.run "dir=$d" "script=$tmp" "version=$version"
    [ "${#cmd[@]}" != 0 ] || { rm -f "$tmp"; die "no run command in the catalog for ${what}"; }
    sdk_row_env "$what" "$d" source.env
    # The installer is here and checked, and has not run. What the entry
    # declares it downloads besides is fetched and checked first; the
    # installer, the follow-up steps and the verify then run as it declares
    # (sdk_declared).
    sdk_declared "$what" "$d"
    sdk_step "${ROW_ENV[@]}" "${SDK_CUT[@]}" "${cmd[@]}" \
        || { rm -rf "$tmpdir"; die "${what} installer failed${SDK_CUT[*]:+ (it ran with no network: what it fetches is declared in its entry)}"; }
    rm -rf "$tmpdir"
    sdk_install_steps "$what" "$d"
    sdk_install_verify "$what" "$d" "$version"
    sdk_declared_done "$what" "$d" "$(sdk_verified_digest "$d")"
}

# sdk_bounded SECONDS CMD...: CMD run in a session of its own with nothing to
# read, and ended with everything it started once SECONDS have passed: 124
# then, else CMD's own exit. The whole group is signaled here, by its id,
# and killed five seconds later if it is still there. `timeout` was not
# enough: a tool whose script traps the signal and goes on (flutter's waits
# for its own lock in a loop) outlived it on a node whose timeout signals
# the one process it started, and what was left kept the directory busy, so
# the partial install could not be removed and the next install was refused
# as in use.
sdk_bounded() {
    local secs="$1" pid t=0
    shift
    setsid "$@" < /dev/null &
    pid=$!
    while kill -0 "$pid" 2>/dev/null; do
        if [ "$t" -ge "$secs" ]; then
            kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
            sleep 5
            kill -KILL -- "-$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
            return 124
        fi
        sleep 1
        t=$((t + 1))
    done
    wait "$pid"
}

# A shallow clone. The tool updates itself in place from here, which a tarball
# cannot do, and it is the form its own tooling expects.
sdk_install_git() {
    local what="$1" d url branch depth commit
    d="$(sdk_dir "$what")"
    sdk_mark_partial "$d"
    # An empty folder is no install: the place a node mounted for one.
    [ -z "$(sdk_meta field "$what" source.fresh_only)" ] || [ ! -d "$d" ] || [ -z "$(ls -A "$d" 2>/dev/null)" ] \
        || die "${what} is already installed at ${d} (aerie toolchains remove ${what} first)"
    url="$(sdk_meta field "$what" source.url)"
    branch="$(sdk_meta field "$what" source.branch)"
    depth="$(sdk_meta field "$what" source.depth)"
    commit="$(sdk_meta field "$what" source.commit)"
    [ -n "$url" ] || die "no clone URL in the catalog for ${what}"
    if [ -n "$commit" ]; then
        # Pinned (a tool pack): exactly the commit somebody approved,
        # whatever the branch has moved on to since, and checked to be it.
        # safe.directory for this command alone: a store on a share that
        # maps every owner to one account (a node's NFS mount) is another
        # user's to git, which then refuses the directory it just made.
        log "fetching ${what} at ${commit:0:12} into ${d}"
        # The system's git, as every check is made: it is the whole check
        # here, and a git a pack put on PATH would say any commit it liked.
        local -a g=(sdk_sys git -c "safe.directory=$d" -C "$d")
        sdk_sys git init -q "$d"
        "${g[@]}" fetch --progress --depth 1 "$url" "$commit"
        "${g[@]}" checkout -q --detach FETCH_HEAD
        [ "$("${g[@]}" rev-parse HEAD)" = "$commit" ] \
            || die "${what}: ${url} answered $("${g[@]}" rev-parse --short HEAD) where ${commit:0:12} was approved"
        # A tool that reads its own version off its repository's tag, and
        # its channel off its branch and origin, finds neither in a checkout
        # fetched by a commit's hash alone. So an entry may name them
        # beside the commit: the tag (source.tag) is fetched by name and
        # kept only where it is at the pinned commit, and the branch
        # (source.branch) is what the checkout is called, following the
        # address it came from. Neither is what holds the checkout: the
        # commit is, and a tag that has moved off it installs nothing.
        local tag
        tag="$(sdk_meta field "$what" source.tag)"
        if [ -n "$tag" ]; then
            "${g[@]}" fetch -q --depth 1 "$url" "refs/tags/${tag}:refs/tags/${tag}" \
                || die "${what}: ${url} has no tag ${tag}, which its entry names for ${commit:0:12}"
            [ "$("${g[@]}" rev-parse "refs/tags/${tag}^{commit}")" = "$commit" ] \
                || die "${what}: the tag ${tag} is at $("${g[@]}" rev-parse --short "refs/tags/${tag}^{commit}") and its entry pins ${commit:0:12}: nothing was installed"
        fi
        if [ -n "$branch" ]; then
            "${g[@]}" checkout -q -B "$branch"
            "${g[@]}" remote add origin "$url"
            "${g[@]}" update-ref "refs/remotes/origin/${branch}" "$commit"
            "${g[@]}" config "branch.${branch}.remote" origin
            "${g[@]}" config "branch.${branch}.merge" "refs/heads/${branch}"
        fi
        # The commit's hash is the check on what was fetched: what the
        # Installed page says of a pack's row, and of a shipped row's whose
        # entry pins the commit.
        local held="the git commit an administrator approved"
        [ -n "$(sdk_meta field "$what" pack)" ] || held="the commit its entry pins"
        SDK_OWN_HELD="$d"
        printf 'sha1\t%s\t%s\n' "$commit" "$held" > "$d/.bb-verified" 2>/dev/null || true
        sdk_mark_exec "$what" "$d"
    else
        log "cloning ${what} (${branch:-default}) into ${d}"
        # --progress: git prints none unless stderr is a terminal, and this runs
        # from the dashboard's job runner, where it is a pipe.
        sdk_sys git clone --progress ${depth:+--depth "$depth"} ${branch:+-b "$branch"} "$url" "$d"
    fi
    [ -z "$(sdk_meta field "$what" source.safe_directory)" ] \
        || git config --global --add safe.directory "$d"
    # The repository is here, and nothing of it has run. What it declares
    # it downloads (pack format 3) is fetched and checked now; its warm-up,
    # its steps and its verify then run as it declares (sdk_declared), so
    # what it did not declare cannot arrive.
    sdk_declared "$what" "$d"
    # Somebody's pack: its steps in a view of their own where this node
    # makes one (sdk_wall), whatever was decided of the network.
    sdk_wall "$what" "$d"
    local -a warm
    sdk_meta_into warm argv "$what" source.warm "dir=$d"
    if [ "${#warm[@]}" != 0 ]; then
        log "$(sdk_meta field "$what" source.warm_note)"
        # Bounded, and asked of nobody: a first --version sat for half an
        # hour on a node with nothing written (12 Oct) and held every
        # toolchain queued behind it. CI=true is how a tool knows no person
        # is there to answer, and what else its own tool wants set for
        # that is the row's to say (source.env, the environment its run and
        # its verify have too); a warm-up that does not finish in the limit
        # fails this toolchain alone, saying so, and the job goes on.
        local rc=0
        local -a ROW_ENV STEP_ENV
        sdk_row_env "$what" "$d" source.env
        sdk_step_env || die "${what}: there is no env among this system's own tools"
        sdk_bounded "${AERIE_WARM_TIMEOUT:-900}" "${STEP_ENV[@]}" CI=true "${ROW_ENV[@]}" "${SDK_CUT[@]}" "${warm[@]}" || rc=$?
        [ "$rc" != 124 ] || sdk_share_said "$what" "$d"
        [ "$rc" != 124 ] || die "${what}: warming did not finish within ${AERIE_WARM_TIMEOUT:-900}s (${warm[*]}); this install is taken off again, and Install retries it"
        [ "$rc" = 0 ] || die "${what}: warming failed (${warm[*]}, exit ${rc}); this install is taken off again, and Install retries it"
    fi
    # A repository that installs more than itself (a tool pack's install
    # steps fetching its binaries) runs them as the script kind does.
    sdk_install_steps "$what" "$d"
    [ -z "$commit" ] || sdk_mark_exec "$what" "$d"
    sdk_install_verify "$what" "$d" ""
    # A pinned repository leaves a receipt whether or not it declares.
    [ -z "$commit" ] || SDK_DECLARED=1
    sdk_declared_done "$what" "$d" "$commit"
}

# sdk_declared WHAT DIR: what an entry declares of its own install, done
# before anything of the entry runs. One code path for every kind of source
# and every entry, a row AerieOS ships or anybody's pack, read from the
# entry alone:
#
#   source.fetch    the downloads it declares (a pack's install.fetch), each
#                   fetched into DIR and held to its sha256 or its
#                   publisher's signature (sdk_fetch_declared);
#   source.offline  its steps run with no network, which a pack that
#                   declares downloads always says;
#   source.online   a sentence: its installer downloads the rest by itself,
#                   and from where. Its declared downloads are fetched and
#                   checked all the same, and its steps keep the network.
#   source.files    small text files a shipped row carries, written into
#                   DIR before anything else here: what a package manager
#                   installs by (sdkmeta.py write_files). A row that says
#                   only this has declared nothing of its downloads.
#
# A row whose own download is held to something it carries (a pin, or its
# publisher's signature under keys it names) has declared by that alone:
# its steps run with no network without saying offline, and online is the
# one way to keep it (sdkmeta.py held_by_entry).
#
# An entry that says none of these is installed as it always was. For
# one that does, SDK_CUT is afterwards the words that run a command with no
# network (sdk_net_cut), or nothing where it says online or this node
# cannot cut, and everything of the entry that runs from here on runs
# behind them: a script's installer and a command's run, the follow-up
# steps, a repository's warm-up, the verify. DIR/.bb-net keeps which it
# was (cut, open, or online with the entry's sentence on the next line),
# for the receipt. Where each kind calls this:
#
#   tarball   after its own download is checked and unpacked
#   script    after its installer is fetched and checked, before it runs
#   git       after the checkout, before its warm-up
#   command   before its command
#
# The entry is asked once (sdkmeta.py declared): nothing for one that
# declares nothing, else a line for what its steps run with and a line a
# download, this machine's and the ones left out for another's.
SDK_DECLARED=""
# The directory whose own download was checked in this run (sdk_verify_download).
SDK_OWN_HELD=""
# The sha256 the first download an entry declared was held to, in this run.
SDK_DECLARED_HELD=""
sdk_declared() {
    local what="$1" d="$2" plan tag net online wrote
    SDK_CUT=()
    SDK_DECLARED=""
    # The small files the row carries (source.files) first: what a package
    # manager installs by, its requirements with their hashes or its lock,
    # which the steps read beside the downloads fetched below.
    wrote="$(sdk_meta files "$what" "$d")" || die "${what}: the files its entry carries could not be written: nothing is installed"
    [ -z "$wrote" ] || log "wrote from its entry: ${wrote//$'\n'/, }"
    plan="$(sdk_meta declared "$what")"
    [ -n "$plan" ] || return 0
    SDK_DECLARED=1
    sdk_fetch_declared "$what" "$d" "$plan"
    IFS=$'\037' read -r tag net online <<< "${plan%%$'\n'*}"
    if [ "$tag" = net ] && [ "$net" = online ]; then
        log "${what} keeps the network for its steps, as its entry says: ${online}"
        printf 'online\n%s\n' "$online" > "$d/.bb-net" 2>/dev/null || true
    elif [ "$plan" = "${plan%%$'\n'*}" ]; then
        # Nothing declared beside it: a row cut because its own download is
        # held (a pin, its publisher's signature), said as that.
        sdk_net_cut "$what" "$d" "${what}'s download is held to what its entry carries"
    else
        sdk_net_cut "$what" "$d"
    fi
}

# sdk_declared_done WHAT DIR ID: the end of an install that declared
# (sdk_declared), or of a pinned repository's: the cut is over, and what
# landed is written down as its receipt, under the commit it was fetched at
# or the sha256 its own download was held to (ID).
sdk_declared_done() {
    SDK_CUT=()
    [ -z "$SDK_DECLARED" ] || sdk_receipt "$1" "$2" "$3"
    SDK_DECLARED=""
}

# sdk_https_only WHAT URL: an address a declared download names is fetched
# over https and nothing else; SDK_PROTO becomes curl's word for it. A
# suite's download is a file on disk (AERIE_TOOLPACKS_FILE_URLS=1, as its packs
# are): a job's seam, read only in the source tree.
SDK_PROTO="=https"
sdk_https_only() {
    SDK_PROTO="=https"
    case "$2" in
        https://*) ;;
        file:///*) { [ -n "$SDK_IN_TREE" ] && [ "${AERIE_TOOLPACKS_FILE_URLS:-}" = 1 ]; } \
                       || die "${1}: a declared download is fetched over https, and ${2} is not"
                   SDK_PROTO="=file" ;;
        *) die "${1}: a declared download is fetched over https, and ${2} is not" ;;
    esac
}

# sdk_fetch_declared WHAT DIR [PLAN]: each download an entry declares
# (source.fetch, a pack's install.fetch: an address, the file inside the
# entry's directory it is kept as, and what holds it), fetched into DIR and
# held before anything uses it: to the sha256 the entry names, or, where
# it names `signed` in the sha256's place, to its publisher's detached
# signature (signed.sig) under the keys the entry carries (signed.keys:
# sdkmeta.py keyring). One that names a platform is fetched on that
# platform alone, which sdkmeta.py decides as it does for a row's address.
# One that answers anything else installs nothing: the directory is the
# partial install the caller takes off again. PLAN is what the entry
# declares as sdk_declared read it; left out, the entry is asked here.
sdk_fetch_declared() {
    local what="$1" d="$2" plan tag url want to tmp got sig keys sigf keyring signer kd n=0 first="" by=""
    if [ "$#" -ge 3 ]; then plan="$3"; else plan="$(sdk_meta declared "$what")"; fi
    SDK_DECLARED_HELD=""
    # On a descriptor of its own: nothing a line runs can read the rest.
    while IFS=$'\037' read -r tag url want to sig keys <&3; do
        case "$tag" in
            fetch) ;;
            # One for another machine: url and want are its file and its platform.
            skip) log "leaving out ${url}: it is for ${want}"; continue ;;
            *) continue ;;
        esac
        sdk_https_only "$what" "$url"
        case "/${to}/" in *"/../"*|"//"*) die "${what}: a declared download is kept inside the pack, and ${to} is not" ;; esac
        sdk_inside "$d" "${d}/${to}" || die "${what}: a declared download is kept inside the pack, and ${to} is not"
        [ -n "$want" ] || [ -n "$sig" ] \
            || die "${what}: ${to} is held to nothing: a declared download names its sha256, or its publisher's signature"
        log "fetching ${to} from ${url}"
        tmp="$(mktemp "${d}/.bb-fetch.XXXXXX")"
        if ! sdk_sys curl -fL --proto "$SDK_PROTO" --proto-redir '=https' --progress-bar --connect-timeout 30 \
                --speed-limit 1024 --speed-time 120 --retry 2 --retry-delay 5 -o "$tmp" "$url"; then
            rm -f "$tmp"
            die "${what}: ${url} could not be fetched: nothing is installed"
        fi
        if [ -n "$want" ]; then
            got="$(sdk_sys sha256sum "$tmp")" || got=""
            got="${got%% *}"
            if [ "$got" != "$want" ]; then
                rm -f "$tmp"
                log "sha256 of what ${url} answered: ${got}"
                log "sha256 expected: ${want}"
                die "${what}: ${to} is not the file its entry pins: nothing is installed"
            fi
            log "verified: sha256 matches what ${what} declares for ${to}"
        else
            # Held by its publisher's signature, under keys the entry
            # carries or names: never a keyring of this machine's.
            [ -n "$keys" ] || { rm -f "$tmp"; die "${what}: ${to} is signed, and its entry names no keys to check it with"; }
            sdk_sys_path gpgv >/dev/null 2>&1 \
                || { rm -f "$tmp"; die "${what}: there is no gpgv here to check the signature of ${to} with: nothing is installed"; }
            sdk_https_only "$what" "$sig"
            # The signature and the keyring made of the keys, in a
            # directory of this one check's own that goes with it.
            kd="$(mktemp -d "${TMPDIR:-/tmp}/bb-sig.XXXXXX")" || { rm -f "$tmp"; die "${what}: no place to check the signature of ${to} in"; }
            sigf="${kd}/sig"
            if ! sdk_sys curl -fsL --proto "$SDK_PROTO" --proto-redir '=https' --connect-timeout 30 --max-time 120 \
                    --retry 2 --retry-delay 5 -o "$sigf" "$sig"; then
                rm -rf "$tmp" "$kd"
                die "${what}: the signature of ${to} (${sig}) could not be fetched: nothing is installed"
            fi
            keyring="$(sdk_meta keyring "$keys" "$what" "$kd")" \
                || { rm -rf "$tmp" "$kd"; die "${what}: no keys named ${keys} to check ${to} with: nothing is installed"; }
            if ! signer="$(sdk_sys gpgv --keyring "$keyring" "$sigf" "$tmp" 2>&1)"; then
                rm -rf "$tmp" "$kd"
                sdk_said_by gpgv "$signer"
                die "${what}: ${to} does not carry its publisher's signature under ${keys}: nothing is installed"
            fi
            rm -rf "$kd"
            signer="$(printf '%s' "$signer" | sed -n 's/.*Good signature from "\([^"]*\)".*/\1/p' | head -1)"
            log "verified: ${to} is signed by ${signer:-a key of its publisher} (${keys})"
        fi
        # Where it really lands, asked again now that it is to be put there.
        sdk_inside "$d" "${d}/${to}" || { rm -f "$tmp"; die "${what}: a declared download is kept inside the pack, and ${to} is not"; }
        mkdir -p "$(dirname "${d}/${to}")"
        rm -f "${d}/${to}"
        mv -f "$tmp" "${d}/${to}"
        n=$((n + 1))
        if [ "$n" = 1 ]; then first="$want"; by="${signer:-a key of its publisher}"; fi
        [ "$n" != 1 ] || SDK_DECLARED_HELD="$want"
    done 3<<< "$plan"
    # An entry with no download of its own (a command over what it
    # declares) is held by these alone: DIR keeps that it was, by the first
    # of them, as it keeps how an entry's own download was checked.
    if [ "$n" -gt 0 ] && [ "${SDK_OWN_HELD:-}" != "$d" ]; then
        if [ -n "$first" ]; then
            printf 'sha256\t%s\t%s\n' "$first" "what its entry declares for each of its ${n} downloads" > "$d/.bb-verified" 2>/dev/null || true
        else
            printf 'gpg\t\tsigned by %s\n' "$by" > "$d/.bb-verified" 2>/dev/null || true
        fi
    fi
}

# sdk_inside DIR PATH: whether PATH's folder really is inside DIR, by where
# both are and not by how PATH is spelled: the nearest folder of PATH that
# exists, with every link in its name followed, is DIR or under it, and
# PATH itself is no folder and no link to one. A pack's repository may
# carry a link at a folder's name, and a file put "inside the pack" through
# it lands wherever the link points.
sdk_inside() {
    local top at
    top="$(cd "$1" 2>/dev/null && pwd -P)" || return 1
    at="$(dirname "$2")"
    while [ ! -e "$at" ] && [ ! -L "$at" ]; do at="$(dirname "$at")"; done
    at="$(cd "$at" 2>/dev/null && pwd -P)" || return 1
    case "${at}/" in "${top}/"*) ;; *) return 1 ;; esac
    [ ! -d "$2" ] || return 1
    return 0
}

# sdk_net_cut WHAT DIR [SAID]: SDK_CUT becomes the words that run a command with no
# network, for an entry whose downloads are declared: a network namespace of
# its own, as the same account where this unshare can say so, else as that
# namespace's root with tar told not to hand files to owners that do not
# exist there. Where the machine keeps user namespaces from an account (a
# distribution's own restriction), the helper a managed node's agent
# installs makes the namespace as root and runs the step as this account
# again (nodes/bb-netcut, through the one sudo rule the agent writes for
# it). A node that can do none of these (a container that forbids
# namespaces, a node whose agent is not root) installs the pack all the
# same, its steps with the network, and says so here and on its receipt.
# DIR/.bb-net keeps which, for the receipt.
#
# A cut of the network alone leaves the step every socket on the disk: the
# system bus's and systemd-resolved's under /run, which any account may
# write and which look names up past the cut, and a daemon's a group of the
# account's may write (in the docker group, which a node not beside its
# controller puts the jobs account in, a step could ask the docker daemon
# for a container with the network and the host's root). So the cut is a
# mount namespace as well, with an empty tmpfs over /run (and over /var/run
# where that is not a link to it): the namespace of the account's own
# where this unshare can make one (SDK_RUN_HIDE), else the helper's, which
# also drops every group. Where /run cannot be covered, the step still runs
# in a network namespace of its own and the receipt says it had the
# network; where a group of the account's reaches a daemon's socket
# (sdk_groups_reach), the helper goes before such a namespace.
SDK_CUT=()
# The node's helper that cuts for this account: a job's seam, a test's
# stand-in read only in the source tree.
SDK_NETCUT_BIN=/usr/local/sbin/bb-netcut
[ -z "$SDK_IN_TREE" ] || SDK_NETCUT_BIN="${AERIE_NETCUT_BIN:-$SDK_NETCUT_BIN}"
# Where the system's daemons keep their sockets, which a cut of the network
# alone leaves in reach: a job's seam, a test's stand-in read only in the
# source tree.
SDK_RUN_DIR=/run
[ -z "$SDK_IN_TREE" ] || SDK_RUN_DIR="${AERIE_SDK_RUN_DIR:-$SDK_RUN_DIR}"
# sdk_groups_reach: whether a group this account holds besides its own may
# write a socket of the system's (a daemon's under /run, which has the
# network and may be root: the docker daemon's, where the account is in its
# group). A user namespace keeps every group the account has and cannot drop
# one, so a step it cuts still reaches that daemon; bb-netcut drops them.
sdk_groups_reach() {
    local own g
    own="$(sdk_sys id -g)" || return 0
    for g in $(sdk_sys id -G); do
        [ "$g" != "$own" ] || continue
        [ -z "$(sdk_sys find "$SDK_RUN_DIR" -xdev -maxdepth 3 -type s -group "$g" -perm -g=w -print -quit 2>/dev/null)" ] \
            || return 0
    done
    return 1
}
# A step relayed through the helper: sudo starts it with a plain environment,
# so the step's own is written to a file only this account reads and read
# back by the step's shell, after the helper has dropped to this account.
# shellcheck disable=SC2016  # the words are for the bash -c that runs them
SDK_NETCUT_RELAY='f="$(mktemp)" || exit 1
su="$1"; shift
export -p > "$f"
"$su" -n "$0" bash -c '\''. "$0"; rm -f "$0"; exec "$@"'\'' "$f" "$@"
rc=$?
rm -f "$f"
exit "$rc"'
# sdk_net_helper SUDO [hides]: whether the node's helper cuts for this
# account, asked for nothing through the one sudo rule for it; with
# `hides`, whether it also covered /run, which it says to what it runs
# (AERIE_NETCUT_RUN): a helper from before it does not.
sdk_net_helper() {
    [ -n "$1" ] && [ -x "$SDK_NETCUT_BIN" ] || return 1
    if [ "${2:-}" = hides ]; then
        # shellcheck disable=SC2016  # for the sh the helper starts
        "$1" -n "$SDK_NETCUT_BIN" sh -c '[ "${AERIE_NETCUT_RUN:-}" = covered ]' 2>/dev/null
    else
        "$1" -n "$SDK_NETCUT_BIN" true 2>/dev/null
    fi
}
# What a namespace of the account's own runs first, as that namespace's
# root, to cover /run: $0 the system's mount, then the words to exec. An
# empty tmpfs only root may write, private to the namespace (unshare's
# own default); /var/run too where it is a folder and not a link. Where a
# mount is refused, nothing runs, and the cut is asked of another way.
# shellcheck disable=SC2016  # the words are for the bash -c that runs them
SDK_RUN_HIDE='o=mode=0755,nosuid,nodev,noexec,size=1m
"$0" -t tmpfs -o "$o" tmpfs /run || exit 125
if [ -d /var/run ] && [ ! -L /var/run ]; then "$0" -t tmpfs -o "$o" tmpfs /var/run || exit 125; fi
exec "$@"'
# sdk_net_try WORDS...: whether a step behind WORDS starts.
sdk_net_try() { "$@" true 2>/dev/null; }
# sdk_net_said SAID DIR REACH: the cut said in the log and kept in DIR/.bb-net
# for the receipt. Where this account's groups reach past it (REACH), its
# steps still run with no network of their own, and are counted as having
# had the network.
sdk_net_said() {
    if [ -n "$3" ]; then
        log "${1}: its steps run with no network, but this account's groups reach a daemon past the cut, so they count as run with it"
        printf 'open\n' > "$2/.bb-net" 2>/dev/null || true
    else
        log "${1}: its steps run with no network"
        printf 'cut\n' > "$2/.bb-net" 2>/dev/null || true
    fi
}
sdk_net_cut() {
    local what="$1" d="$2" said="${3:-${1} declares its downloads}"
    SDK_CUT=()
    local reach=""
    if sdk_groups_reach; then reach=1; fi
    # The system's own unshare, sudo, id, bash, env and mount, by where they
    # are (sdk_sys_path): what stands in front of a step is never a name a
    # pack's bin folder on PATH could answer to.
    local un su me my sh en mt
    un="$(sdk_sys_path unshare)" || un=""
    su="$(sdk_sys_path sudo)" || su=""
    sh="$(sdk_sys_path bash)" || { un=""; su=""; }
    en="$(sdk_sys_path env)" || un=""
    mt="$(sdk_sys_path mount)" || mt=""
    me="$(sdk_sys id -u)" && my="$(sdk_sys id -g)" || un=""
    local -a helper=("$sh" -c "$SDK_NETCUT_RELAY" "$SDK_NETCUT_BIN" "$su")
    # The account's own namespace with /run covered: made as that
    # namespace's root, which may mount there, then the account again in
    # one inside it (its files its own), or that root with tar told not to
    # hand files to owners that do not exist there.
    local -a own=() root=()
    if [ -n "$un" ] && [ -n "$mt" ]; then
        own=("$un" --user --map-root-user --net --mount "$sh" -c "$SDK_RUN_HIDE" "$mt" "$un" --user --map-user="$me" --map-group="$my")
        root=("$en" TAR_OPTIONS=--no-same-owner "$un" --user --map-root-user --net --mount "$sh" -c "$SDK_RUN_HIDE" "$mt")
    fi
    local open=""
    if [ -n "$reach" ] && sdk_net_helper "$su" hides; then
        SDK_CUT=("${helper[@]}")
    elif [ "${#own[@]}" != 0 ] && sdk_net_try "${own[@]}"; then
        SDK_CUT=("${own[@]}")
    elif [ "${#root[@]}" != 0 ] && sdk_net_try "${root[@]}"; then
        SDK_CUT=("${root[@]}")
    elif sdk_net_helper "$su" hides; then
        SDK_CUT=("${helper[@]}")
    # /run left as it is from here on: cut, and counted as with the network.
    elif [ -n "$reach" ] && sdk_net_helper "$su"; then
        SDK_CUT=("${helper[@]}") open=1
    elif [ -n "$un" ] && "$un" --user --map-user="$me" --map-group="$my" --net true 2>/dev/null; then
        SDK_CUT=("$un" --user --map-user="$me" --map-group="$my" --net) open=1
    elif [ -n "$un" ] && "$un" --user --map-root-user --net true 2>/dev/null; then
        SDK_CUT=("$en" TAR_OPTIONS=--no-same-owner "$un" --user --map-root-user --net) open=1
    elif sdk_net_helper "$su"; then
        SDK_CUT=("${helper[@]}") open=1
    fi
    if [ "${#SDK_CUT[@]}" = 0 ]; then
        log "${said}, but this node cannot cut the network for a step (this account may make no network namespace, and no bb-netcut makes one for it): its steps run with it"
        printf 'open\n' > "$d/.bb-net" 2>/dev/null || true
    elif [ -n "$open" ]; then
        log "${said}: its steps run with no network, but the system's sockets under /run stay in their reach here, so they count as run with it"
        printf 'open\n' > "$d/.bb-net" 2>/dev/null || true
    else
        sdk_net_said "$said" "$d" ""
    fi
}

# A WALLED VIEW FOR SOMEBODY'S PACK. A pack's steps run as the account that
# owns the whole toolchain store, so the cut of the network alone leaves a
# step free to write another tool's files there, or to read what else this
# account keeps. Where the node's helper can (bb-netcut --own, a managed
# node), every step of a pack runs in a view of its own: this pack's
# folder alone writable, everything else read-only, this account's home,
# the workspace and AerieOS's state out of sight, its own scratch folders
# and its own process space. A shipped row's steps are AerieOS's own and
# are not walled (some install beside their folder by design).
#
# sdk_wall WHAT DIR: SDK_CUT becomes the walled helper for a pack where
# this node walls a step, with the network kept where its steps keep it or
# were never cut (SDK_CUT empty). DIR/.bb-wall keeps which, for the receipt:
# walled, or open with the reason said in the log.
# shellcheck disable=SC2016  # the words are for the bash -c that runs them
SDK_WALL_RELAY='su="$1" own="$2" keep="$3" n="$4"; shift 4
w=(--own "$own")
while [ "$n" -gt 0 ]; do w+=(--hide "$1"); shift; n=$((n - 1)); done
[ -z "$keep" ] || w+=(--keep-net)
f="$(mktemp "$own/.bb-env.XXXXXX")" || exit 1
export -p > "$f"
"$su" -n "$0" "${w[@]}" -- bash -c '\''. "$0"; rm -f "$0"; exec "$@"'\'' "$f" "$@"
rc=$?
rm -f "$f"
exit "$rc"'
sdk_wall() {
    local what="$1" d="$2" su sh real keep="" h
    [ -n "$(sdk_meta field "$what" pack.url 2>/dev/null)" ] || return 0
    su="$(sdk_sys_path sudo)" || su=""
    sh="$(sdk_sys_path bash)" || sh=""
    real="$(sdk_sys realpath -e -- "$d" 2>/dev/null)" || real=""
    # What is kept out of its sight, each by its real path where it is a
    # folder: this account's home, the workspace, AerieOS's state here.
    local -a hide=()
    product_found /var/lib '{slug}'
    for h in "${HOME:-}" "${WORKSPACE:-}" "${AERIE_VAR:-$REPLY}"; do
        [ -n "$h" ] && h="$(sdk_sys realpath -e -- "$h" 2>/dev/null)" && [ -d "$h" ] && [ "$h" != / ] || continue
        # Never the folder the store is in itself: its place there is made again by the helper.
        hide+=("$h")
    done
    [ "${#SDK_CUT[@]}" != 0 ] || keep=--keep-net
    local -a ask=(--own "$real")
    for h in "${hide[@]}"; do ask+=(--hide "$h"); done
    [ -z "$keep" ] || ask+=(--keep-net)
    local why="no bb-netcut that makes one for this account"
    # shellcheck disable=SC2016  # for the sh the helper starts
    if [ -n "$su" ] && [ -n "$sh" ] && [ -n "$real" ] && [ -x "$SDK_NETCUT_BIN" ] \
            && { why="$("$su" -n "$SDK_NETCUT_BIN" "${ask[@]}" -- sh -c '[ "${AERIE_NETCUT_WALL:-}" = walled ]' 2>&1 >/dev/null)"; } ; then
        SDK_CUT=("$sh" -c "$SDK_WALL_RELAY" "$SDK_NETCUT_BIN" "$su" "$real" "$keep" "${#hide[@]}" "${hide[@]}")
        log "${what}: its steps run in a view of their own, where its folder alone is theirs to write"
        printf 'walled\n' > "$d/.bb-wall" 2>/dev/null || true
    else
        # The helper's own sentence where it gave one, its first line, cut to a line.
        why="$(printf '%s\n' "$why" | sed -n '1{s/^bb-netcut: //;s/[^[:print:]]//g;p;}' | cut -c1-200)"
        log "${what}: this node cannot give a pack's steps a view of their own (${why:-the helper refused, and said nothing}), so they run as this account does, with its files in reach"
        printf 'open\n' > "$d/.bb-wall" 2>/dev/null || true
    fi
}

# sdk_receipt WHAT DIR COMMIT: what a pinned install left behind, written
# down: the commit pins the pack's own files,
# and what its install steps fetched from somewhere else had no trail. Every
# file's sha256 and one hash over them all go into DIR/.bb-receipt and the
# store's log (sdkmeta.py receipt), which the Installed page reads. A
# receipt that could not be written fails nothing: the install is whole.
sdk_receipt() {
    local said
    if said="$(sdk_meta receipt "$2" "$3" "$1" 2>&1)"; then
        log "$said"
    else
        log "no receipt was kept for ${1}: ${said}"
    fi
}

# The programs a tool pack runs by path, marked executable: what its
# verbs, steps and verify name and what is in its bin directories
# (toolpacks.recipe lists them). A file committed through a forge's web
# editor carries no executable bit, and every run of it was 'Permission
# denied'. Run after the checkout and again after the steps, which may have
# downloaded into bin/. A path the pack does not have yet is passed over.
sdk_mark_exec() {
    local what="$1" d="$2" p
    local -a files dirs
    sdk_meta_into files argv "$what" source.exec "dir=$d"
    sdk_meta_into dirs argv "$what" source.exec_dirs "dir=$d"
    for p in "${files[@]}"; do
        [ ! -f "$p" ] || [ -x "$p" ] || { log "marking ${p#"$d"/} executable"; chmod a+x "$p"; }
    done
    for p in "${dirs[@]}"; do
        [ ! -d "$p" ] || find "$p" -maxdepth 1 -type f ! -perm -u+x -exec chmod a+x {} +
    done
}

# Something already in the image, pointed at the install directory.
sdk_install_command() {
    local what="$1" d need
    d="$(sdk_dir "$what")"
    sdk_mark_partial "$d"
    need="$(sdk_meta field "$what" source.requires)"
    # What the command needs is looked for where its step will look: npm
    # comes from the node pack, on the PATH the step is handed (sdk_store).
    [ -z "$need" ] || sdk_store command -v "$need" >/dev/null 2>&1 \
        || die "${need} is not in this image"
    mkdir -p "$d"
    local -a cmd ROW_ENV
    sdk_meta_into cmd argv "$what" source.run "dir=$d"
    sdk_row_env "$what" "$d" source.env
    log "installing ${what} into ${d}"
    # Nothing of the entry has run. What it declares it downloads is
    # fetched and checked first, and its command then runs as it declares
    # (sdk_declared).
    sdk_declared "$what" "$d"
    sdk_step "${ROW_ENV[@]}" "${SDK_CUT[@]}" "${cmd[@]}" \
        || die "${what}: its install command failed${SDK_CUT[*]:+ (it ran with no network: what it fetches is declared in its entry)}"
    # A stable path to whatever the run produced under a revisioned name, so
    # that everything pointing at it survives the next release.
    local find_at link_at exe
    find_at="$(sdk_meta field "$what" source.link.find)"
    link_at="$(sdk_meta field "$what" source.link.as)"
    if [ -n "$find_at" ] && [ -n "$link_at" ]; then
        exe="$(find "$d" -path "$find_at" -type f 2>/dev/null | head -1)"
        # RELATIVE to the link's own directory: the store is mounted at
        # /sdk in the controller and at /mnt/... on a node, so an absolute
        # target written by one is a dangling link on the other. realpath -s
        # does not resolve links on the way; where it has no --relative-to
        # (macOS) the absolute form is the one machine's answer, as before.
        local at rel
        at="${link_at//\{dir\}/$d}"
        if [ -n "$exe" ]; then
            rel="$(realpath -s --relative-to="$(dirname "$at")" "$exe" 2>/dev/null)" || rel="$exe"
            ln -sfn "${rel:-$exe}" "$at"
        fi
    fi
    # ...under the first download it declared, where it declared any: a
    # command has no download of its own for its receipt to name.
    sdk_declared_done "$what" "$d" "$SDK_DECLARED_HELD"
    log "${what} ready at ${d}"
}

# The optional extra commands a recipe runs after its installer: .NET's
# workload, and anything like it. `optional` carries the warning to print when
# one fails, because a workload that will not install does not undo an SDK
# that did.
sdk_install_steps() {
    local what="$1" d="$2" i=0 note soft
    while :; do
        local -a cmd ROW_ENV
        sdk_meta_into cmd argv "$what" "source.then.${i}.run" "dir=$d"
        [ "${#cmd[@]}" != 0 ] || break
        note="$(sdk_meta field "$what" "source.then.${i}.note")"
        soft="$(sdk_meta field "$what" "source.then.${i}.optional")"
        [ -z "$note" ] || log "$note"
        sdk_row_env "$what" "$d" "source.then.${i}.env"
        if ! sdk_step "${ROW_ENV[@]}" "${SDK_CUT[@]}" "${cmd[@]}"; then
            [ -n "$soft" ] || die "${what}: a required step failed${SDK_CUT[*]:+ (it ran with no network: what it fetches is declared in its entry, install.fetch in a manifest)}"
            warn "$soft"
        fi
        i=$((i + 1))
    done
}

# Run after installing, so a broken unpack fails here rather than the first
# time somebody tries to use the thing.
sdk_install_verify() {
    local what="$1" d="$2" version="$3"
    local -a cmd ROW_ENV
    sdk_meta_into cmd argv "$what" source.verify "dir=$d" "version=$version"
    [ "${#cmd[@]}" != 0 ] || return 0
    sdk_row_env "$what" "$d" source.env
    # Captured rather than piped into head: a pipeline reports head's exit
    # status, so a verify that failed would have read as passing, and closing
    # the pipe early can kill the producer with SIGPIPE, which pipefail then
    # reports as a failure that never happened.
    local out
    out="$(sdk_step "${ROW_ENV[@]}" "${SDK_CUT[@]}" "${cmd[@]}" 2>&1)" \
        || die "${what} installed but ${cmd[0]} does not run: ${out}"
    printf '%s\n' "${out%%$'\n'*}"
}

sdk_install() {
    sdk_operator_only install "$@"
    local what="${1:-}" root kind; root="$(sdk_root)"
    [ -n "$what" ] || die "usage: aerie toolchains install <toolchain> (aerie toolchains list names them)"
    if [ "$what" = tizen ]; then sdk_install_tizen; return 0; fi
    kind="$(sdk_meta field "$what" source.kind 2>/dev/null)" || kind=""
    # The same full-id escape hatch removal has: `aerie emu images` prints ids the
    # catalog does not list, and what can be removed by id has to be
    # reinstallable by id, or the warning a removal prints names a command
    # that does not work. An image flavor by name lands here too. Both reach
    # this through `aerie emu image add`; `aerie toolchains` refuses them first.
    [ -n "$kind" ] || case "$what" in android:*\;*) kind=sdkmanager ;; esac
    [ -n "$kind" ] || { sdk_image_flavor "$what" >/dev/null && kind=sdkmanager; }
    [ -n "$kind" ] || die "unknown toolchain: ${what} (aerie toolchains list names them)"
    # The internet before anything is touched: a machine with none was
    # told by a urllib traceback, or curl's "Could not resolve host", cut
    # short in the row's red line. A versioned android id has no catalog row
    # to ask, and its host is sdkmanager's, which the row for it names.
    # Reach answers 1 exactly when it has the sentence, which set -e took for
    # a failure and ended the install on, silently.
    local why=""
    case "$what" in android:*\;*) why="$(sdk_meta reach android:platform-tools 2>/dev/null)" || true ;;
                    *)            why="$(sdk_meta reach "$what" 2>/dev/null)" || true ;; esac
    [ -z "$why" ] || die "${what} cannot be installed here: ${why}"
    mkdir -p "$root"
    # ...and a tool that cannot run from a share (source.local_disk) on a
    # store that is one, before fifteen minutes of a first run say it: not
    # refused where the node's agent mounted a folder of the node's own
    # disk at its place, which is then what holds it.
    case "$what" in android:*) ;; *)
        why="$(sdk_meta field "$what" source.local_disk 2>/dev/null)" || why=""
        local share=""
        [ -z "$why" ] || share="$(sdk_share "$(sdk_dir "$what")")"
        [ -z "$share" ] || die "${what} cannot be kept on this toolchain store, a share (${share}): ${why}; installed from the Library, a node whose agent is root keeps it on its own disk"
        ;;
    esac
    [ "$kind" = sdkmanager ] || sdk_clear_interrupted "$(sdk_dir "$what")"
    [ "$kind" = sdkmanager ] || sdk_clear_toolless "$what" "$(sdk_dir "$what")"
    # EXIT rather than RETURN: a failing step here reaches `die`, which exits
    # the process, and a RETURN trap never fires on that path.
    trap sdk_install_cleanup EXIT
    trap sdk_install_aborted TERM INT
    case "$kind" in
        sdkmanager) sdk_install_android "$what" ;;
        tarball)    sdk_install_tarball "$what" ;;
        script)     sdk_install_script  "$what" ;;
        git)        sdk_install_git     "$what" ;;
        command)    sdk_install_command "$what" ;;
        *) die "the catalog gives ${what} an unknown source kind: ${kind}" ;;
    esac
    local -a after=()
    # A versioned android id (a platform a project pins, an emulator image)
    # has no catalog row to carry an `after`, and asking printed "no
    # toolchain named ... in the catalog" into the job's log after a
    # successful install.
    case "$what" in android:*\;*) ;; *) sdk_meta_into after argv "$what" source.after ;; esac
    local line; for line in "${after[@]}"; do log "$line"; done
    case "$kind" in
        tarball|script|git) log "${what} ready: new shells pick it up; this one: eval \"\$(aerie toolchains env)\"" ;;
    esac
    [ -z "${SDK_PARTIAL:-}" ] || rm -f "$(sdk_partial_marker "$SDK_PARTIAL")"
    SDK_PARTIAL=""
    # Cleared here rather than up front: an install that fails leaves the
    # toolchain absent, and a marker cleared on the way in would have let the
    # next restart quietly fetch what the operator had removed.
    rm -f "$(sdk_removed_marker "$what")"
}

# Not in the catalog: everything there installs, and this cannot. Kept because
# the question keeps coming up and the honest answer has two halves.
sdk_install_tizen() {
    cat <<'EOF'
Tizen is Samsung's OS, and where it runs decides whether you want it:

  TVs, signage and appliances   alive and current. Samsung ships Tizen on
                                every smart TV, and licenses it to other TV
                                makers. This is the reason to install it.
  Watches                       over. Samsung moved Galaxy Watch to Wear OS
                                with the Watch 4 in 2021, so for a watch app:
                                    aerie emu image add wear
  Phones                        discontinued in 2017.

There is no headless installer worth automating (Samsung ships a GUI Java
bundle), so putting it on the toolchain store is a manual job:

  1. Download the Ubuntu package from
     https://developer.tizen.org/development/tizen-studio/download
  2. Install it with its --accept-license flag into  $(aerie toolchains root)/tizen
  3. aerie toolchains env   (picks up tools/ide/bin for tizen and tools for sdb)
EOF
}

# A toolchain's folder taken off the store. On a share, a file some running
# program still has open cannot go with it: the server keeps it under a
# hidden name (.nfsXXXX, or .fuse_hidden on an export over FUSE) until the
# program lets go, so rm ends on a directory that is not empty. An update
# that begins with this remove then stopped with the toolchain gone and
# nothing installed in its place (the JDK, its lib/modules held by a running
# JVM, 19 Nov). Where such files are all that is left, the folder is set
# aside under .gone in the store, which frees its name for the install; the
# program goes on with the file it holds, and the next remove clears .gone
# of what has been let go since. Anything else left is a failure, as before.
sdk_rm_tree() {
    local d="$1" gone left why
    # A folder of the node's own disk mounted here is emptied; the mount
    # and the folder are the node's agent's to take away after.
    if sdk_placed "$d"; then
        sdk_clear_dir "$d" || die "could not remove what is in ${d}"
        return 0
    fi
    gone="$(dirname "$d")/.gone"
    if [ -d "$gone" ]; then
        rm -rf "${gone:?}"/* 2>/dev/null || true
        rmdir "$gone" 2>/dev/null || true
    fi
    why="$(rm -rf "$d" 2>&1)" || true
    [ -e "$d" ] || return 0
    left="$(find "$d" ! -type d ! -name '.nfs*' ! -name '.fuse_hidden*' -print -quit 2>/dev/null || true)"
    [ -z "$left" ] || die "could not remove ${d}: ${why:-something in it would not go}"
    if ! { mkdir -p "$gone" && mv "$d" "$gone/$(basename "$d").$(date +%s)"; }; then
        die "could not remove ${d}: a program still has a file of it open, and what is left would not move aside (${why})"
    fi
    log "a program still running has a file of it open: what is left is set aside in ${gone} until it lets go"
}

sdk_remove() {
    sdk_operator_only remove "$@"
    local what="${1:-}" d marker
    # What the catalog says it is, so that adding a toolchain really is one edit:
    # a list of names repeated here is a toolchain that installs and will not
    # come off again.
    local kind; kind="$(sdk_meta field "$what" source.kind 2>/dev/null)" || kind=""
    [ -n "$kind" ] || { sdk_image_flavor "$what" >/dev/null && kind=sdkmanager; }
    if [ -z "$kind" ]; then
        case "$what" in
            # A full sdkmanager id (system-images;android-30;google_apis;x86_64
            # and the like). No catalog row names one, because they are not a
            # fixed list: which exist here depends on what has been installed.
            # `aerie emu images` lists them.
            android:*\;*)
                kind=sdkmanager
                # A typo'd id would otherwise reach sdkmanager, which fetches
                # the whole remote repository before deciding it has nothing to
                # uninstall: a minute of network for a misspelling. Every id
                # of this shape maps to a directory, so ask the disk first.
                [ -d "${ANDROID_HOME:-/opt/android-sdk}/$(printf '%s' "${what#android:}" | tr ';' '/')" ] \
                    || die "${what} is not installed (aerie emu images lists what is)"
                ;;
            # tizen is not in the catalog (nothing there can install it), but
            # it is a directory on the share like any other, so it comes off
            # like one.
            tizen) ;;
            *) die "unknown toolchain: ${what} (aerie toolchains list names them)" ;;
        esac
    fi
    # Then the marker, before anything is deleted, so an uninstall that dies
    # half way still counts as one having been asked for: a hook re-fetching
    # 1.3GB behind a failed removal is the surprise this exists to stop. After
    # the name is checked, though: a typo used to leave a marker behind for a
    # toolchain that does not exist.
    marker="$(sdk_removed_marker "$what")"
    mkdir -p "$(dirname "$marker")" 2>/dev/null && : > "$marker" || true
    if [ "$kind" != sdkmanager ]; then
        d="$(sdk_find "$what")" || die "${what} is not installed"
        log "removing ${d}"
        sdk_rm_tree "$d"
        return 0
    fi
    case "$kind" in
        sdkmanager)
            # No refusal here without sdkmanager: removing needs only the
            # package's directory, which sdkmgr deletes itself when the
            # command-line tools are not there.
            local pkg="${what#android:}" v image="" rest
            if rest="$(sdk_image_flavor "$what")"; then
                image="${rest%%	*}"; pkg="$image"
            fi
            sdk_android_list_forget
            if [ -n "$image" ]; then
                local dir api abi
                for dir in "${ANDROID_HOME:-/opt/android-sdk}/system-images"/*/"$image"; do
                    [ -d "$dir" ] || continue
                    api="$(basename "$(dirname "$dir")")"
                    for abi in "$dir"/*/; do
                        [ -d "$abi" ] || continue
                        log "removing system-images;${api};${image};$(basename "$abi")"
                        sdk_android_clear_stale_installer "system-images;${api};${image};$(basename "$abi")"
                        sdkmgr --uninstall "system-images;${api};${image};$(basename "$abi")"
                    done
                    # The flavor directory is left behind by the uninstall,
                    # empty, and an empty directory with the right name is what
                    # made a removed image keep answering "installed".
                    rmdir "$dir" 2>/dev/null || true
                done
                sdk_relink_android
                return 0
            fi
            if [ -n "$(sdk_meta field "$what" source.versioned 2>/dev/null)" ]; then
                    # Versioned the same way going out: uninstall every version
                    # that is actually present, from the directory rather than
                    # from a guess about which one was installed.
                    for v in "${ANDROID_HOME:-/opt/android-sdk}/$pkg"/*/; do
                        [ -d "$v" ] || continue
                        log "removing ${pkg};$(basename "$v")"
                        sdk_android_clear_stale_installer "${pkg};$(basename "$v")"
                        sdkmgr --uninstall "${pkg};$(basename "$v")"
                    done
                    sdk_relink_android
                    return 0
            fi
            # A top-level package whose directory under ANDROID_HOME is one of
            # our symlinks (the emulator is the only one in the catalog) is
            # deleted by sdkmanager as *the link*, leaving the payload sitting
            # on the share: 820MB reported as removed and still spent. So
            # resolve where it really lives before asking, and clear that.
            # (ndk, cmake, platforms and the system images are directories
            # *below* a link, so sdkmanager deletes the real bytes itself.)
            local store=""
            if [ -L "${ANDROID_HOME:-/opt/android-sdk}/$pkg" ]; then
                store="$(readlink -f "${ANDROID_HOME:-/opt/android-sdk}/$pkg")"
            fi
            sdk_android_clear_stale_installer "$pkg"
            sdkmgr --uninstall "$pkg"
            if [ -n "$store" ] && [ -d "$store" ] && [ -n "$(ls -A "$store" 2>/dev/null)" ]; then
                log "clearing ${store}: sdkmanager removed the link, not the files"
                rm -rf "${store:?}"
            fi
            # The directories above a removed image: sdkmanager takes the abi
            # and leaves android-30/google_apis/ standing, and an empty
            # directory with the right name is what makes a removed image keep
            # answering "installed".
            case "$pkg" in
                system-images\;*)
                    local left
                    left="${ANDROID_HOME:-/opt/android-sdk}/$(printf '%s' "$pkg" | tr ';' '/')"
                    rmdir "$left" 2>/dev/null || true
                    rmdir "$(dirname "$left")" 2>/dev/null || true
                    rmdir "$(dirname "$(dirname "$left")")" 2>/dev/null || true
                    ;;
            esac
            sdk_relink_android
            return 0 ;;
    esac
}

# aerie emu images: the android system images actually installed here.
#
# Not a catalog matter: which exist depends on what has been installed, and an
# image lands there by a choice on the Emulator tab or aerie emu add, never by
# a baseline. One TSV line each (id, API level, flavor, size, the AVDs built
# on it) so the tab can offer to remove the ones nobody is using. Forty-four
# gigabytes of them accumulated here before there was any way to see them.
# Which AVDs are built on a given image. An AVD names one exactly, in a line
# like `image.sysdir.1=system-images/android-36/google_apis/x86_64/`, and
# will not boot without it, which is the difference between an image that is
# spare and one that something depends on. Two flavors at the same API level
# are not interchangeable here: an AVD asking for google_apis does not accept
# google_apis_playstore, however alike they look on the shelf.
sdk_avd_users() {
    local home="${ANDROID_AVD_HOME:-$HOME/.android/avd}" cfg dir want="$1"
    [ -d "$home" ] || return 0
    for cfg in "$home"/*.avd/config.ini; do
        [ -f "$cfg" ] || continue
        # Spaces around the = are allowed: avdmanager writes them, the
        # emulator's own rewrites do not, and both turn up in one directory.
        dir="$(sed -n 's|^[[:space:]]*image\.sysdir\.1[[:space:]]*=[[:space:]]*||p' "$cfg" | head -1)"
        dir="${dir%/}"
        [ "$(printf '%s' "$dir" | tr '/' ';')" = "$want" ] || continue
        printf '%s\n' "$(basename "$(dirname "$cfg")" .avd)"
    done
}

sdk_images() {
    local base d api kind abi id users
    base="${ANDROID_HOME:-/opt/android-sdk}/system-images"
    [ -d "$base" ] || return 0
    while IFS= read -r d; do
        [ -n "$(ls -A "$d" 2>/dev/null)" ] || continue
        abi="$(basename "$d")"; kind="$(basename "$(dirname "$d")")"
        api="$(basename "$(dirname "$(dirname "$d")")")"
        id="system-images;${api};${kind};${abi}"
        users="$(sdk_avd_users "$id" | paste -sd, -)"
        printf '%s\t%s\t%s\t%s\t%s\n' \
            "$id" "$api" "$kind" \
            "$(du -sk "$d" 2>/dev/null | cut -f1)" "$users"
    done < <(find -L "$base" -mindepth 3 -maxdepth 3 -type d 2>/dev/null | sort -V)
}

cmd_toolchains() { sdk_entry sdk_cmd_toolchains "$@"; }
sdk_cmd_toolchains() {
    local sub="${1:-status}"; shift || true
    case "$sub" in
        status|"")  sdk_status "$@" ;;
        # `aerie toolchains --local` reads as a flag on the bare command, which is
        # how anyone would type it; the dispatch would otherwise take it
        # for a subcommand and print the usage line.
        --local)    sdk_status --local ;;
        root)       printf '%s\n' "$(sdk_root)" ;;
        env)        sdk_env_snippet ;;
        list)       sdk_meta names ;;
        plan)       sdk_plan "$@" ;;
        install)    sdk_not_image install "$@"; sdk_install "$@"; sdk_write_env ;;
        check)      sdk_check "$@" ;;
        versions)   sdk_versions "$@" ;;
        relink)     sdk_relink_android ;;
        update)     sdk_not_image update "$@"; sdk_update "$@"; sdk_write_env ;;
        remove)     sdk_not_image remove "$@"; sdk_remove "$@"; sdk_write_env ;;
        images|flavors)
            die "system images are the emulator's, not a toolchain: aerie emu ${sub} $*" ;;
        *) die "usage: aerie toolchains [status [--local]|root|env|list|plan X|versions|check|relink|install X|update X|remove X]" ;;
    esac
}

# Whether a name is a system image: a full sdkmanager id, or a flavor by its
# catalog key or its short name (tv, wear, playstore).
sdk_is_image() {
    case "${1#android:}" in system-images\;*) return 0 ;; esac
    sdk_image_flavor "$1" >/dev/null
}

# A system image is not a toolchain: it exists at every API level at once, and
# which one to have is a question about what is being tested. So it has a
# verb of its own under aerie emu, and this one says where that is rather than
# quietly doing the same thing under a second name.
sdk_not_image() {
    local verb="$1" x; shift
    for x in "$@"; do
        sdk_is_image "$x" || continue
        case "$verb" in
            remove) die "${x#android:} is a system image, not a toolchain: aerie emu image remove ${x#android:}" ;;
            *)      die "${x#android:} is a system image, not a toolchain: aerie emu image add ${x#android:}" ;;
        esac
    done
}

# aerie emu images|flavors|image add|remove: the system images on this machine's
# toolchain store, which is where they live even though they are not
# toolchains. The operator's, like aerie toolchains install: sdk_install and
# sdk_remove refuse inside a Claude session on their own.
cmd_emu_images() { sdk_entry sdk_cmd_emu_images "$@"; }
sdk_cmd_emu_images() {
    local sub="$1"; shift || true
    case "$sub" in
        images)
            if [ "${1:-}" = --available ]; then sdk_meta images; else sdk_images; fi ;;
        flavors) sdk_meta flavors ;;
        image)
            local verb="${1:-}" id="${2:-}"
            [ -n "$id" ] || die "usage: aerie emu image add|remove ID (aerie emu images --available lists them, aerie emu flavors names the short ones)"
            sdk_is_image "$id" || die "${id} is not a system image: aerie emu images --available lists them"
            [ -z "${CLAUDECODE:-}${AERIE_AGENT:-}" ] || die "a system image is the operator's to add or remove, and this is an agent's session.
Ask them to do it from the dashboard's Emulator page, or to
run: aerie emu image ${verb} ${id}
If you ARE the operator at this keyboard: env -u CLAUDECODE -u AERIE_AGENT aerie emu image ${verb} ${id}"
            case "$verb" in
                add)    sdk_install "android:${id#android:}"; sdk_write_env ;;
                remove) sdk_remove "android:${id#android:}"; sdk_write_env ;;
                *) die "usage: aerie emu image add|remove ID" ;;
            esac ;;
    esac
}
