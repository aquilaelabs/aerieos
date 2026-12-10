"""Enroll node, as one file to download.

The Nodes page's Enroll dialog asks its questions (the name, the account jobs
run as, whether sessions run there, how the machine reaches the controller
and at what address), and the answer is a script: the provisioner this
controller ships, with those answers and the enroll token inside, and for a
node behind WireGuard the tunnel's config as well. Run once as root on the
machine, it brings the tunnel up, checks the controller answers through it,
provisions and enrolls. It is built on the press and kept nowhere: the
uploaded config holds the node's private key, and the token is good once,
so the file the browser saves is the only copy of either.

WireGuard from a config the person's router made: the router is the home
end, so the one-way rule (the node may open the controller's port and
nothing else; the controller and the LAN open the session ports back) is
the router's to enforce, and home_rules says what to put there. What the
script installs on the node is narrowed so it routes nothing but the
controller into the tunnel (AllowedIPs), runs nothing of the config's own
(PostUp and the like), and keeps the tunnel open from behind a cloud
provider's NAT (PersistentKeepalive). The narrowing is hygiene, not the
security: the node is the end not trusted, and root there can undo it.

Through a public hostname: the controller is
published at a name by a tunnel something at home dials out (Cloudflare
Tunnel, Tailscale Funnel, ngrok, frp, a reverse SSH to a box with an
address: any of them), set to forward /api/v1/agent/ and answer everything
else 404, so the node dials a public name over HTTPS, nothing at home is
opened, and the node never learns the home address: it only ever talks to
the tunnel's edge. Such a node is hosting only: the controller cannot open
its session ports back through the tunnel. It verifies the hostname's
public certificate rather than pinning the controller's own, which it never
sees. Nothing here is the tunnel's own: the dialog prints the rule, with
cloudflared's config as one way to write it.

Stdlib only; nodes.py hands in the provisioner's bytes.
"""
import base64
import os
import ipaddress
import re
import sys
import time
import urllib.parse

REACH = ("lan", "wireguard", "public")
# The doors in for SSH: a tunnel client on the node, switched from
# its row. cloudflared publishes port 22 at a hostname of its own with a
# tunnel token; Tailscale joins the node to a tailnet with an auth key and
# answers ssh there (tailscale ssh), with no public name at all.
DOORS = ("cloudflared", "tailscale")
# Lines a router's config carries that the node's copy goes without: a
# resolver (only the controller is reached, by address, and wg-quick's DNS
# needs resolvconf), commands wg-quick would run as root, and settings that
# route more than the controller.
_DROP = re.compile(r"^\s*(DNS|PreUp|PostUp|PreDown|PostDown|SaveConfig|Table)\s*=", re.I)
_NAME = re.compile(r"[^A-Za-z0-9._-]")


RELEASE_PUB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "aerieos-release.pub")
# The file's one reader (scripts/lib, which the image carries beside this
# directory): the build's signer and aerie lint read it there too.
_lib = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib")
if _lib not in sys.path:
    sys.path.insert(0, _lib)
import releasepub  # noqa: E402


def release_keys():
    """AerieOS's release keys as this build names them (config/aerieos-release.pub:
    a line of 64 hex characters for the key the builds sign with, and a
    second for its spare), the first one first; [] while it names
    none, and for a file that does not parse, which release_keys_why says
    and aerie lint fails on."""
    return releasepub.read(RELEASE_PUB)[0]


def release_keys_why():
    """Why this build names no release key, or "" when it names one."""
    return releasepub.read(RELEASE_PUB)[1]


def release_key():
    """The key the builds sign with, or "" while the build names none."""
    return (release_keys() or [""])[0]


def pins(agent=None):
    """What an enrollment carries so the node's first agent is not taken on
    the word of whatever answers it: the provisioner's arguments, as a list
    of words. --release-key is AerieOS's release key, with its spare after a
    comma, so the key the builds sign with can be replaced by the
    spare and this node still take its updates: the node pins them as it
    enrolls and takes only agent updates the release signed after that.
    --agent-digest is the agent this controller ships now (`agent`:
    nodes.agent_file's digest), which the provisioner holds the agent
    that arrives to before any of it runs, where it had only the digest the
    same answer named. --agent-sig is the release's signature over that
    digest, where this controller's build made one (nodes.agent_sig) and
    there is a key to check it under: the provisioner verifies it before
    the agent runs. A build with no signature (one made outside the
    release's build) carries the digest alone, and the provisioner says so.
    The Enroll script, the Nodes page's token-only commands and the
    controller's own node all carry these, from here."""
    out = []
    keys = release_keys()
    if keys:
        out += ["--release-key", ",".join(keys)]
    digest = str((agent or {}).get("digest") or "")
    if re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        out += ["--agent-digest", digest]
        sig = str((agent or {}).get("sig") or "")
        if keys and re.fullmatch(r"[0-9a-f]{128}", sig):
            out += ["--agent-sig", sig]
    return out


def reach_words(url, pin):
    """What each of the Nodes page's token-only commands carries for an
    https controller held to `pin` (tls.node_reach's: the controller's own
    key, or `ca`), as the Enroll script carries it: `url` the address to
    name, `curl` the options its fetch takes, `provisioner` and `agent` the
    words that follow the command's own. A key's pin is of base64's
    characters, so each word stands unquoted in a shell."""
    if not pin or not re.fullmatch(r"ca|sha256//[A-Za-z0-9+/]{43}=", pin):
        return {"url": url, "curl": "", "provisioner": "", "agent": ""}
    return {"url": url, "curl": f"-k --pinnedpubkey {pin}" if pin != "ca" else "",
            "provisioner": f"--controller-pin {pin}", "agent": f"--pin {pin}"}


def controller_host(url):
    """The host part of the controller's URL, '' when it is not a URL."""
    u = urllib.parse.urlparse((url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        return ""
    return u.hostname


def parse_wg(conf):
    """What a WireGuard config says, or why it cannot be used: the
    interface's IPv4 address (the node's address in the tunnel), and that
    there is a key and a peer with an endpoint to dial."""
    sect, iface, peers = "", {}, []
    for raw in (conf or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        m = re.fullmatch(r"\[(\w+)\]", line)
        if m:
            sect = m.group(1).lower()
            if sect == "peer":
                peers.append({})
            continue
        if "=" not in line:
            continue
        k, v = (x.strip() for x in line.split("=", 1))
        if sect == "interface":
            iface[k.lower()] = v
        elif sect == "peer" and peers:
            peers[-1][k.lower()] = v
    if not iface.get("privatekey"):
        return {"error": "that is not a WireGuard config: it has no [Interface] with a PrivateKey"}
    if len(peers) != 1:
        return {"error": f"the config names {len(peers)} peers; a node's has one, the router"}
    if not peers[0].get("publickey") or not peers[0].get("endpoint"):
        return {"error": "the config's [Peer] has no PublicKey or no Endpoint, so the node would have nothing to dial"}
    addr = ""
    for a in (iface.get("address") or "").split(","):
        try:
            ip = ipaddress.ip_interface(a.strip())
        except ValueError:
            continue
        if ip.version == 4:
            addr = str(ip.ip)
            break
    if not addr:
        return {"error": "the config's [Interface] has no IPv4 Address, which is what the controller reaches the node at"}
    return {"addr": addr, "endpoint": peers[0]["endpoint"]}


def narrow_wg(conf, controller_ip):
    """The config the node runs: the router's, with AllowedIPs the
    controller alone, the dropped lines gone, and a keepalive."""
    out, sect, keep = [], "", False
    for raw in (conf or "").splitlines():
        line = raw.strip()
        m = re.fullmatch(r"\[(\w+)\]", line.split("#", 1)[0].strip())
        if m:
            if sect == "peer" and not keep:
                out.append("PersistentKeepalive = 25")
            sect = m.group(1).lower()
            out.append(line)
            continue
        if _DROP.match(line):
            continue
        if sect == "peer" and re.match(r"^\s*AllowedIPs\s*=", line, re.I):
            out.append(f"AllowedIPs = {controller_ip}/32")
            continue
        if sect == "peer" and re.match(r"^\s*PersistentKeepalive\s*=", line, re.I):
            keep = True
        out.append(line)
    if sect == "peer" and not keep:
        out.append("PersistentKeepalive = 25")
    if not any(re.match(r"^\s*AllowedIPs\s*=", x, re.I) for x in out):
        i = max(i for i, x in enumerate(out) if x.lower() == "[peer]")
        out.insert(i + 1, f"AllowedIPs = {controller_ip}/32")
    return "\n".join(out).strip() + "\n"


def check(answers, again=False):
    """The answers, cleaned, or {"error": why}. `answers` is the dialog's:
    name, user, sessions (bool), reach, controller (the URL as the node
    will reach it) and, for WireGuard, wg_conf (the router's file). With
    `again` (a node enrolling once more) the secrets may be left
    out: the node keeps its WireGuard config and its door's secret."""
    reach = str(answers.get("reach") or "lan")
    if reach not in REACH:
        return {"error": f"no such way to reach the controller: {reach}"}
    url = str(answers.get("controller") or "").strip().rstrip("/")
    host = controller_host(url)
    # A URL is read past a line break or a tab inside it, so one that
    # carries any is refused here: the address is written into the script.
    if not host or not url.isprintable() or re.search(r"\s", url):
        return {"error": "the controller's address is a URL the node dials, like http://192.168.1.10:7680"}
    out = {"reach": reach, "controller": url, "sessions": answers.get("sessions") is not False}
    # The machine's system: the built script carries that system's
    # provisioner family and refuses another machine by name. Vetted ones,
    # or any with dev features on; an unknown one is said back.
    import systems
    sid = str(answers.get("system") or systems.DEFAULT)
    if not systems.get(sid):
        return {"error": f"no such system: {sid}; one of {', '.join(x['id'] for x in systems.SYSTEMS)}"}
    if not systems.allowed(sid):
        return {"error": f"{systems.get(sid)['name']} has not been walked on a node yet: it is offered behind Offer dev features (Settings), tagged dev"}
    out["system"] = sid
    # A door in for SSH: which recipe, its name, and its secret.
    door = str(answers.get("door") or "")
    if door:
        if door not in DOORS:
            return {"error": f"no such door: {door}; one of {', '.join(DOORS)}"}
        dhost = str(answers.get("door_host") or "").strip().lower()
        secret = str(answers.get("door_secret") or "").strip()
        if door == "cloudflared" and not re.fullmatch(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?", dhost):
            return {"error": "cloudflared's door is a hostname of its own, like ssh-vps.example.com (not the "
                             "controller's): the public hostname set on the tunnel in Zero Trust"}
        if (not secret and not again) or len(secret) > 4000 or any(c.isspace() for c in secret):
            return {"error": "the door's secret is one line: cloudflared's tunnel token, or Tailscale's auth key"}
        out.update(door=door, door_host=dhost if door == "cloudflared" else "", door_secret=secret,
                   door_close22=answers.get("door_close22") is True)
    if reach == "public":
        # A public name over HTTPS, verified by the system's CAs: an address
        # or plain http here is a LAN enrollment wearing the wrong word.
        if urllib.parse.urlparse(url).scheme != "https":
            return {"error": f"through a public hostname the controller is reached over https at the "
                             f"tunnel's name, like https://bb.example.com, not {url}"}
        try:
            ipaddress.ip_address(host)
            return {"error": f"through a public hostname the controller is reached at the tunnel's "
                             f"name, not an address ({host}): the name is what the tunnel routes"}
        except ValueError:
            pass
        # Hosting only, whatever was ticked: the controller cannot reach
        # back through the tunnel to a session's ports.
        out.update(sessions=False, tunnel_host=host.lower())
    # The box closed on itself: for a node with no sessions, whose
    # ports the controller never reaches back to.
    out["firewall"] = answers.get("firewall") is True and not out["sessions"]
    # The features ticked, each bb-sandbox's own install once the node
    # has enrolled; the firewall rides as its own flag above.
    feats = answers.get("features") if isinstance(answers.get("features"), list) else []
    bad = [str(f) for f in feats if f not in FEATURES]
    if bad:
        return {"error": f"no such feature: {', '.join(bad)}; one of {', '.join(FEATURES)}"}
    out["features"] = sorted(set(feats))
    if reach == "wireguard":
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            return {"error": f"through WireGuard the controller is reached by its address on your network, "
                             f"not a name ({host}): nothing resolves names through the tunnel"}
        conf = str(answers.get("wg_conf") or "")
        if len(conf) > 8000:
            return {"error": "that file is too big to be a WireGuard config"}
        if again and not conf.strip():
            # The node's own /etc/wireguard/bb.conf is the config: the
            # script installs that copy into its run (WG_AFTER).
            out.update(wg_conf="", tunnel_addr=str(answers.get("tunnel_addr") or ""), endpoint="",
                       controller_ip=str(ip))
        else:
            wg = parse_wg(conf)
            if wg.get("error"):
                return wg
            out.update(wg_conf=narrow_wg(conf, str(ip)), tunnel_addr=wg["addr"],
                       endpoint=wg["endpoint"], controller_ip=str(ip))
    return out


# The features Enroll node offers a tick for, as bb-sandbox names them.
FEATURES = ("vmhost",)

WG_BEGIN = "base64 -d > \"$dir/bb.conf\" <<'WGCONF'"
# The door's secret, the same way: in the script until it has run.
DOOR_BEGIN = "base64 -d > \"$dir/door-secret\" <<'DOORSECRET'"
DOOR_AFTER = ": # the door's secret left this file once the node enrolled; the node keeps it"
# What stands where the config was, once it has run: the tunnel's config as
# this node installed it.
WG_AFTER = ('[ -r /etc/wireguard/bb.conf ] || { echo "the WireGuard config left this file once the node '
            'enrolled, and /etc/wireguard/bb.conf is not here either: make a new script on the Nodes page" >&2; '
            'exit 1; }; install -m 600 /etc/wireguard/bb.conf "$dir/bb.conf"')


def _b64(data):
    s = base64.b64encode(data if isinstance(data, bytes) else data.encode()).decode()
    return "\n".join(s[i:i + 76] for i in range(0, len(s), 76))


def filename(name, nid=""):
    """enroll-NAME-ID.sh: the id in the name, so a script on disk says
    which row it is for; the row shows the same id."""
    base = _NAME.sub('-', name or 'node').strip('-') or 'node'
    return f"enroll-{base}-{_NAME.sub('-', str(nid))}.sh" if nid else f"enroll-{base}.sh"


STORE_FLAGS = ("data", "toolchains", "cache", "artifacts", "appdata")


def build(ans, *, name, user, token, expires, provisioner, family=b"", again=False, machine="", stores=None, agent=None):
    """The script, as text. `ans` is check's answer. With `again`
    the secrets are the node's own (its WireGuard config installed from
    /etc/wireguard, its door left as it is), and `machine` binds the
    script to the machine the node enrolled from: the provisioner refuses
    to run elsewhere, and the controller refuses the enrollment too.
    `stores` ({role: path}, the node's own as it reports them) rides as
    the provisioner's store flags, so a node enrolled again keeps its
    stores where they are rather than coming back on the defaults.
    `agent` ({digest, sig}: the agent this controller ships and the
    release's signature over it) rides as what the provisioner holds the
    agent it fetches to (pins). `ans["controller_pin"]`, where the caller
    found one for the address (tls.node_reach), is what the controller's
    https is held to: the provisioner fetches under it and the node pins it."""
    # The token by a file in the script's own folder, which only root
    # reads: on the provisioner's command line it would be there for every
    # account of the machine to read for the minutes the run takes.
    flags = [f"--controller {_q(ans['controller'])}", '--token-file "$dir/token"']
    if ans.get("controller_pin"):
        flags.append(f"--controller-pin {_q(ans['controller_pin'])}")
    if machine:
        flags.append(f"--machine {_q(machine)}")
    if user and user != "bb":
        flags.append(f"--user {_q(user)}")
    for role in STORE_FLAGS:
        path = str((stores or {}).get(role) or "")
        if path.startswith("/") and not re.search(r"\s", path):
            flags.append(f"--{role} {_q(path)}")
    if not ans["sessions"]:
        flags.append("--session-user none")
    if ans["reach"] == "public":
        flags.append("--reach public")
    # The release key the node pins, and what its first agent is held to
    # before it runs: the digest this controller ships and the release's
    # signature over it (pins).
    words = pins(agent)
    flags += [f"{words[i]} {words[i + 1]}" for i in range(0, len(words), 2)]
    if ans.get("door"):
        flags.append(f"--door {_q(ans['door'])}")
        if ans.get("door_host"):
            flags.append(f"--door-host {_q(ans['door_host'])}")
        if ans.get("door_close22"):
            flags.append("--door-close22")
    if ans.get("firewall"):
        flags.append("--firewall")
    # A system not walked yet, picked under Offer dev features: its family
    # may be one the provisioner has never run on, which it refuses without
    # --dev, and the script stopped there having changed nothing
    # (Arch).
    import systems
    if not (systems.get(ans.get("system") or "") or {}).get("vetted"):
        flags.append("--dev")
    for f in ans.get("features") or []:
        flags.append(f"--feature {_q(f)}")
    when = time.strftime("%d %b %Y %H:%M UTC", time.gmtime(expires))
    lines = [
        "#!/usr/bin/env bash",
        f"# AerieOS: enroll {_one_line(name)} {'again ' if again else ''}as a node of {_one_line(ans['controller'])}.",
        *(["# Made for the machine it enrolled from: it refuses to run on another, and",
           "# so does the controller. The node keeps its own secrets; none is in here.",
           "# Running it is the repair: every step checks before it acts, puts back what",
           "# is missing or has drifted, and leaves what is right alone."] if again else []),
        "# Made on the Nodes page's Enroll node. Run it as root on the machine:",
        "# sudo bash THIS_FILE",
        "#",
        f"# It holds an enrollment token, good once, until {when}.",
        *(["# Until it has run it holds this node's WireGuard private key as well:",
           "# once the node has enrolled it takes the WireGuard config out of itself",
           "# (the node's copy is /etc/wireguard/bb.conf) and keeps the rest, which",
           "# can be changed and run again on this machine with a new token."]
          if ans["reach"] == "wireguard" else []),
        *(["# Until it has run it holds the door's secret as well (a tunnel token or",
           "# an auth key): once the node has enrolled it takes that out of itself."]
          if ans.get("door") else []),
        "set -euo pipefail",
        # One block, read whole before any of it runs: the end of it rewrites
        # this file, and bash otherwise reads a script as it goes.
        "{",
        '[ "$(id -u)" -eq 0 ] || { echo "run this as root: sudo bash $0" >&2; exit 1; }',
        'command -v base64 >/dev/null 2>&1 || { echo "this needs base64 (coreutils)" >&2; exit 1; }',
        'dir="$(mktemp -d)"',
        "trap 'rm -rf \"$dir\"' EXIT",
        # printf is the shell's own: the token is on no command line here either.
        f"( umask 077; printf '%s\\n' {_q(token)} > \"$dir/token\" )",
        "base64 -d > \"$dir/provision-linux.sh\" <<'PROVISIONER'",
        _b64(provisioner),
        "PROVISIONER",
    ]
    if family:
        # The picked system's family file, beside the core, which sources it
        # and refuses a machine of another family by name.
        lines += ["base64 -d > \"$dir/provision-family.sh\" <<'FAMILY'", _b64(family), "FAMILY"]
    if ans["reach"] == "wireguard" and ans.get("wg_conf"):
        lines += [WG_BEGIN, _b64(ans["wg_conf"]), "WGCONF",
                  'chmod 600 "$dir/bb.conf"']
        flags.append('--wg-conf "$dir/bb.conf"')
    elif ans["reach"] == "wireguard":
        lines.append(WG_AFTER)
        flags.append('--wg-conf "$dir/bb.conf"')
    if ans.get("door") and ans.get("door_secret"):
        # The chmod stands after the block, so it outlives the block being
        # taken out of the file on success: on the next run (the repair)
        # there is no secret to chmod, and set -e ended the script on it
        # before anything ran. The provisioner keeps
        # the door's installed secret when none is handed to it.
        lines += [DOOR_BEGIN, _b64(ans["door_secret"]), "DOORSECRET",
                  '[ ! -f "$dir/door-secret" ] || chmod 600 "$dir/door-secret"']
        flags.append('--door-secret "$dir/door-secret"')
    elif ans.get("door"):
        lines.append(DOOR_AFTER)
    lines.append(f'bash "$dir/provision-linux.sh" {" ".join(flags)} "$@"')
    # Only after the provisioner succeeded (set -e ends a failed run above,
    # with the secrets still in here for another try): each secret block out
    # of this file, the rest kept to be changed and run again, which then
    # takes the tunnel's config as installed and the door's service as it
    # is. The old copy shredded where shred exists, since a rename leaves
    # its blocks.
    for begin, end, after, said in (
            (WG_BEGIN, "WGCONF", WG_AFTER, "the WireGuard config is out of %s now; this node keeps its own in /etc/wireguard/bb.conf"),
            (DOOR_BEGIN, "DOORSECRET", DOOR_AFTER, "the door secret is out of %s now; this node keeps it")):
        if (begin == WG_BEGIN and not (ans["reach"] == "wireguard" and ans.get("wg_conf"))) \
                or (begin == DOOR_BEGIN and not (ans.get("door") and ans.get("door_secret"))):
            continue
        lines += [
            "if [ -f \"$0\" ] && grep -qxF " + _q(begin) + " \"$0\"; then",
            '    new="$(mktemp "$0.XXXXXX")"',
            "    awk -v b=" + _q(begin) + " -v r=" + _q(after)
            + " '$0 == b { print r; skip = 1; next } skip && $0 == \"" + end + "\" { skip = 0; next } !skip' \"$0\" > \"$new\"",
            '    chmod --reference="$0" "$new" 2>/dev/null || chmod 600 "$new"',
            '    if command -v shred >/dev/null 2>&1; then shred -u "$0"; else rm -f "$0"; fi',
            '    mv "$new" "$0"',
            "    printf '\\n== " + said + "\\n' \"$0\"",
            "fi"]
    lines += ["exit 0", "}", ""]
    return "\n".join(lines)


def _q(s):
    """A word for the script's command line, single-quoted."""
    return "'" + str(s).replace("'", "'\\''") + "'"


def _one_line(s):
    """Words for a comment in the script: whatever would end the line, or
    is not a character a person reads, is a space, so nothing written
    after it is ever a line of its own."""
    return "".join(ch if ch.isprintable() else " " for ch in str(s))


def home_rules(ans, port):
    """What the home end enforces so the tunnel is one-way, for the person
    to apply on their router: words first, then the rules in nftables'
    form, which an OpenWrt or any Linux router takes as they are."""
    if ans["reach"] == "public":
        return hostname_rules(ans, port)
    if ans["reach"] != "wireguard":
        return ""
    node, ctl = ans["tunnel_addr"], ans["controller_ip"]
    return (
        f"On the router, so this node can open the controller and nothing else: from {node} through the "
        f"tunnel, allow TCP to {ctl} port {port} and replies to connections the LAN opened; drop "
        f"everything else it starts. The controller opens the session port (7684) to {node}, so "
        f"traffic from the LAN to it stays allowed, and the router routes the tunnel's addresses to the "
        f"LAN without masquerading them.\n\n"
        f"# nftables (OpenWrt, or any Linux router), in the forward chain:\n"
        f"ip saddr {node} ct state established,related accept\n"
        f"ip saddr {node} ip daddr {ctl} tcp dport {port} accept\n"
        f"ip saddr {node} drop\n"
        f"# ...and in the input chain, the router itself:\n"
        f"ip saddr {node} ct state established,related accept\n"
        f"ip saddr {node} drop\n")


def hostname_rules(ans, port):
    """What the home end does so the hostname reaches the agent's API and
    nothing else: the rule in words, for whatever tunnel publishes the name,
    then cloudflared's config as one way to write it. The tunnel is its
    own program's to keep up; the controller's own gate (nodes.
    tunnel_refuses) answers the hostname on the agent's API alone as well,
    so a wider rule still reaches no page."""
    host = ans.get("tunnel_host") or controller_host(ans["controller"])
    return (
        f"At home, the tunnel that publishes {host} (Cloudflare Tunnel, Tailscale Funnel, ngrok, frp, or "
        f"another) forwards only the path /api/v1/agent/ to the controller at CONTROLLER_LAN_ADDRESS:{port}, "
        f"and answers everything else at that name 404, so it serves no page. Nothing on your router "
        f"changes, and the node only ever talks to the tunnel's edge.\n\n"
        f"With cloudflared, in its config.yml (or the same two public hostname rules in Zero Trust):\n"
        f"ingress:\n"
        f"  - hostname: {host}\n"
        f"    path: ^/api/v1/agent/\n"
        f"    service: http://CONTROLLER_LAN_ADDRESS:{port}\n"
        f"  - hostname: {host}\n"
        f"    service: http_status:404\n"
        f"  - service: http_status:404\n")
