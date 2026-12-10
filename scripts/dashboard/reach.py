"""The bell's rows sent elsewhere, per person and per kind
(every NAS system has it).

Each person keeps destinations on their Profile (Where the bell reaches
you): email over SMTP (the server set in Controller settings' Mail
section), a webhook, and ntfy, Gotify, Pushover, Telegram, Discord and
Slack as presets of it. Each destination says which kinds of row it takes
(an ask waiting on you, what a node needs, a red CI run, an invitation, a
file changed in two places) and a quiet window during which nothing is
sent. The minute loop composes each person's bell on the server (the
server's bell_rows), sends each destination the rows it has not sent yet,
one message per tick, holds a repeat while a row's key is unchanged, and
forgets a key once its row has left, so the same thing said again later is
sent again. What a destination holds that is a secret (a token, a webhook
address, the SMTP password) is sealed under the install key.

  STATE/reach.json   {uid: {"dest": [{id, kind, name, on, kinds, quiet,
                      fields}], "sent": {dest id: {row key: at}}}}
"""
import os
import sys
import datetime
import email.message
import http.client
import ipaddress
import json
import secrets
import smtplib
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
import sealtext
sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))  # the product's names
import product  # noqa: E402

STATE = None
write_json = None
seal = None
unseal = None
sealing = None
smtp_settings = None         # () -> {host, port, security, user, password, from}
_lock = threading.Lock()
TIMEOUT = 20
MAX_DEST = 12
MAX_ROWS = 12                # rows in one message
KINDS = ("asks", "needs", "ci", "invites", "sync", "disk", "power", "host", "backup")
KIND_WORDS = {"asks": "a session asking for your answer", "needs": "what a node or a space needs",
              "ci": "a red CI run", "invites": "an invitation to a space", "sync": "a file changed in two places",
              "disk": "a disk failing or hot, a pool or an array slot gone, on this machine",
              "power": "this machine on its UPS battery, or the UPS not answering", "host": "security updates to this machine's own packages, or a restart they need",
              "backup": "a backup of this machine that failed or has not run in two days"}
# Each channel: the fields it takes (name, label, secret?) in the order the
# page draws them.
CHANNELS = {
    "email": {"label": "Email", "fields": [("to", "Address", False)]},
    "webhook": {"label": "Webhook", "fields": [("url", "URL", True), ("header", "Header (optional, Name: value)", True)]},
    "ntfy": {"label": "ntfy", "fields": [("server", "Server", False), ("topic", "Topic", False), ("token", "Access token (optional)", True)]},
    "gotify": {"label": "Gotify", "fields": [("server", "Server", False), ("token", "App token", True)]},
    "pushover": {"label": "Pushover", "fields": [("user", "User key", True), ("token", "App token", True)]},
    "telegram": {"label": "Telegram", "fields": [("token", "Bot token", True), ("chat", "Chat id", False)]},
    "discord": {"label": "Discord", "fields": [("url", "Webhook URL", True)]},
    "slack": {"label": "Slack", "fields": [("url", "Webhook URL", True)]},
}
# The field of a channel that is an address the person wrote, and whether it
# may be one on the local network: a webhook, ntfy and Gotify are often a
# server of the person's own, the others are services on the internet.
ADDRESS = {"webhook": ("url", True), "ntfy": ("server", True), "gotify": ("server", True),
           "discord": ("url", False), "slack": ("url", False)}


def configure(**deps):
    globals().update({k: v for k, v in deps.items() if k in globals()})
    if "state" in deps:
        globals()["STATE"] = Path(deps["state"])


# ---- the store ------------------------------------------------------------------

def _file():
    return STATE / "reach.json"


def _load():
    try:
        d = json.loads(_file().read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def _save(d):
    write_json(_file(), d, mode=0o600)


def _keep(v):
    """A secret field sealed under the install key where there is one."""
    if seal and sealing and sealing():
        return sealtext.wrap(seal(str(v).encode()))
    return str(v)


def _open(v):
    v = str(v or "")
    if sealtext.is_sealed(v):
        try:
            return unseal(sealtext.unwrap(v)).decode() if unseal else ""
        except Exception:                                   # noqa: BLE001 (Locked, or damaged: no value)
            return ""
    return v


def _secret_names(kind):
    return {n for n, _, s in CHANNELS.get(kind, {}).get("fields", []) if s}


def _dests(uid):
    return [d for d in (_load().get(uid) or {}).get("dest", []) if isinstance(d, dict)]


def list_for(uid):
    """The person's destinations for Profile: a secret field says only
    whether it is set."""
    out = []
    for d in _dests(uid):
        secret = _secret_names(d.get("kind", ""))
        out.append({"id": d["id"], "kind": d.get("kind", ""), "name": d.get("name", ""), "on": d.get("on", True),
                    "kinds": [k for k in d.get("kinds", []) if k in KINDS], "quiet": d.get("quiet") or None,
                    "fields": {k: ("set" if v else "") if k in secret else v for k, v in (d.get("fields") or {}).items()},
                    "last": d.get("last") or {}})
    return out


def _quiet_ok(q):
    if not q:
        return True
    try:
        for k in ("from", "to"):
            h, m = str(q[k]).split(":")
            if not (0 <= int(h) < 24 and 0 <= int(m) < 60):
                return False
    except (KeyError, ValueError, TypeError, AttributeError):
        return False
    return True


def set_dest(uid, req):
    """A destination added or changed: {dest} or {error}. A secret field
    left empty on a change keeps what it had."""
    kind = str(req.get("kind") or "")
    if kind not in CHANNELS:
        return {"error": f"a destination is one of {', '.join(CHANNELS)}"}
    fields = req.get("fields") if isinstance(req.get("fields"), dict) else {}
    kinds = [k for k in (req.get("kinds") or []) if k in KINDS] if isinstance(req.get("kinds"), list) else list(KINDS)
    quiet = req.get("quiet") if isinstance(req.get("quiet"), dict) else None
    if quiet and not _quiet_ok(quiet):
        return {"error": "a quiet window is two times of day, as 22:00 to 07:00"}
    with _lock:
        d = _load()
        mine = d.setdefault(uid, {"dest": [], "sent": {}})
        did = str(req.get("id") or "")
        was = next((x for x in mine["dest"] if x.get("id") == did), None) if did else None
        if did and was is None:
            return {"error": "no such destination"}
        if was is None and len(mine["dest"]) >= MAX_DEST:
            return {"error": f"{MAX_DEST} destinations are the most kept"}
        rec = dict(was or {"id": secrets.token_hex(4), "kind": kind, "made": int(time.time())})
        rec["kind"] = kind
        rec["name"] = str(req.get("name") or rec.get("name") or CHANNELS[kind]["label"])[:60]
        rec["on"] = req.get("on") is not False
        rec["kinds"] = kinds
        rec["quiet"] = {"from": str(quiet["from"]), "to": str(quiet["to"])} if quiet else None
        secret = _secret_names(kind)
        kept = dict(rec.get("fields") or {})
        for name, _label, _s in CHANNELS[kind]["fields"]:
            v = str(fields.get(name) or "").strip()
            if v and ADDRESS.get(kind, ("",))[0] == name:
                try:
                    _address(v, ADDRESS[kind][1], resolve=False)
                except Refused as e:
                    return {"error": str(e)}
            if name in secret:
                if v:
                    kept[name] = _keep(v)
            else:
                kept[name] = v[:300]
        rec["fields"] = kept
        missing = [label for name, label, s in CHANNELS[kind]["fields"] if not kept.get(name) and "optional" not in label.lower()]
        if missing:
            return {"error": f"{CHANNELS[kind]['label']} needs {', '.join(missing)}"}
        if was is None:
            mine["dest"].append(rec)
        else:
            mine["dest"] = [rec if x.get("id") == did else x for x in mine["dest"]]
        _save(d)
    return {"ok": True, "dest": next(x for x in list_for(uid) if x["id"] == rec["id"])}


def set_on(uid, did, on):
    """A destination switched on or off, its settings kept: {dest}
    or {error}."""
    with _lock:
        d = _load()
        mine = d.get(uid) or {}
        rec = next((x for x in (mine.get("dest") or []) if x.get("id") == did), None)
        if rec is None:
            return {"error": "no such destination"}
        rec["on"] = on is True
        d[uid] = mine
        _save(d)
    return {"ok": True, "dest": next(x for x in list_for(uid) if x["id"] == did)}


def remove(uid, did):
    with _lock:
        d = _load()
        mine = d.get(uid) or {}
        before = len(mine.get("dest") or [])
        mine["dest"] = [x for x in (mine.get("dest") or []) if x.get("id") != did]
        (mine.get("sent") or {}).pop(did, None)
        if len(mine["dest"]) == before:
            return {"error": "no such destination"}
        d[uid] = mine
        _save(d)
    return {"ok": True}


def forget(uid):
    with _lock:
        d = _load()
        if d.pop(uid, None) is not None:
            _save(d)


# ---- sending --------------------------------------------------------------------

class Refused(ValueError):
    """An address a message is not sent to, with the sentence that says why."""


def _resolve(host, port):
    """Every address the name stands for."""
    try:
        return sorted({a[4][0].split("%")[0] for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)})
    except (OSError, UnicodeError) as e:
        raise urllib.error.URLError("the address's name was not found") from e


def _bad_address(ip, lan):
    """Whether a message is never sent to this address: this machine
    itself, a link-local address (where a host answers for its own
    services) and the ranges nothing is served from; and, for a channel
    that is a service on the internet, anything that is not."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return True
    a = getattr(a, "ipv4_mapped", None) or a
    if a.is_loopback or a.is_link_local or a.is_multicast or a.is_unspecified or a.is_reserved:
        return True
    return not lan and not a.is_global


def _address(url, lan=True, resolve=True):
    """The address checked before anything is sent to it: http or https
    (https alone for a service on the internet), a host, and no address
    _bad_address names. With `resolve`, the name is looked up and each
    address it stands for is held to the same; returns the one to connect
    to, so what was checked is what is reached."""
    try:
        u = urllib.parse.urlsplit(str(url))
        host, port = u.hostname or "", u.port
    except ValueError:
        raise Refused("that is not an address") from None
    if u.scheme not in (("http", "https") if lan else ("https",)):
        raise Refused("the address starts with http:// or https://" if lan else "the address starts with https://")
    if not host:
        raise Refused("the address names no host")
    refused = Refused("that address is not one a message is sent to" if lan else "the address is one on the internet")
    try:
        literal = str(ipaddress.ip_address(host))
    except ValueError:
        literal = ""
    name = host.lower().rstrip(".")
    if (literal and _bad_address(literal, lan)) or name == "localhost" or name.endswith(".localhost"):
        raise refused
    if not resolve:
        return ""
    ips = [literal] if literal else _resolve(host, port or (443 if u.scheme == "https" else 80))
    if not ips or any(_bad_address(ip, lan) for ip in ips):
        raise refused
    return ips[0]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is an answer, never followed: where it points was not
    checked."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        del req, fp, code, msg, headers, newurl


def _pinned(cls, ip):
    """A connection class that connects to `ip` whatever the name resolves
    to by then, the name still what TLS and the Host header carry."""
    def make(host, **kw):
        c = cls(host, **kw)
        c._create_connection = lambda addr, *a, **k: socket.create_connection((ip, addr[1]), *a, **k)
        return c
    return make


class _PinHTTP(urllib.request.HTTPHandler):
    def __init__(self, ip):
        super().__init__()
        self.ip = ip

    def http_open(self, req):
        return self.do_open(_pinned(http.client.HTTPConnection, self.ip), req)


class _PinHTTPS(urllib.request.HTTPSHandler):
    def __init__(self, ip):
        super().__init__()
        self.ip = ip

    def https_open(self, req):
        return self.do_open(_pinned(http.client.HTTPSConnection, self.ip), req, context=self._context)


def _post(url, data, headers=None, lan=False):
    """One POST to an address _address passes, to the address it checked,
    with no redirect followed. Behind a proxy the proxy does the
    connecting, so the check is all that holds."""
    ip = _address(url, lan)
    u = urllib.parse.urlsplit(url)
    proxied = bool(urllib.request.getproxies().get(u.scheme)) and not urllib.request.proxy_bypass(u.hostname or "")
    opener = urllib.request.build_opener(_NoRedirect) if proxied else urllib.request.build_opener(_NoRedirect, _PinHTTP(ip), _PinHTTPS(ip))
    req = urllib.request.Request(url, data=data, method="POST", headers={"User-Agent": "AerieOS", **(headers or {})})
    with opener.open(req, timeout=TIMEOUT) as r:
        return r.status


def _post_json(url, body, headers=None, lan=False):
    return _post(url, json.dumps(body).encode(), {"Content-Type": "application/json", **(headers or {})}, lan)


# The generic webhook's body, by its format number: what a receiver somebody
# wrote reads. Format 1 is title, text, lines and url as they always were,
# and with them `format` and `rows`: each thing the message is about with
# its kind (the bell's own word for the row), a key that stays the same
# while the row stands, its title, its text and its address. So a receiver
# routes by kind and tells one row from the next by its key, never by
# reading the sentences. A key is only ever added; one that changed meaning
# would be a new number.
WEBHOOK_FORMAT = 1


def webhook_body(title, lines, url="", rows=None):
    """What a generic webhook is sent (WEBHOOK_FORMAT)."""
    return {"format": WEBHOOK_FORMAT, "title": title, "text": "\n".join(lines), "lines": list(lines), "url": url,
            "rows": [{"kind": str(r.get("kind") or ""), "key": str(r.get("key") or ""), "title": str(r.get("title") or ""),
                      "text": str(r.get("text") or ""), "url": str(r.get("url") or "")} for r in rows or []]}


def _send(dest, title, lines, url="", rows=None):
    """One message to one destination; raises on failure with its reason.
    `rows` is what it is about, for a destination that takes more than
    words (the generic webhook)."""
    kind = dest.get("kind")
    f = {k: _open(v) for k, v in (dest.get("fields") or {}).items()}
    text = "\n".join(lines)
    if kind == "email":
        s = smtp_settings() if smtp_settings else {}
        if not s.get("host"):
            raise RuntimeError("no mail server is set: Controller settings, Mail")
        msg = email.message.EmailMessage()
        msg["Subject"] = title
        msg["From"] = s.get("from") or s.get("user") or f"{product.SLUG}@localhost"
        msg["To"] = f.get("to", "")
        msg.set_content(text + (f"\n\n{url}\n" if url else ""))
        port = int(s.get("port") or (465 if s.get("security") == "tls" else 587))
        if s.get("security") == "tls":
            srv = smtplib.SMTP_SSL(s["host"], port, timeout=TIMEOUT)
        else:
            srv = smtplib.SMTP(s["host"], port, timeout=TIMEOUT)
        with srv:
            if s.get("security") == "starttls":
                srv.starttls()
            if s.get("user"):
                srv.login(s["user"], s.get("password") or "")
            srv.send_message(msg)
        return
    if kind == "webhook":
        headers = {}
        if f.get("header") and ":" in f["header"]:
            k, v = f["header"].split(":", 1)
            headers[k.strip()] = v.strip()
        _post_json(f["url"], webhook_body(title, lines, url, rows), headers, lan=True)
    elif kind == "ntfy":
        headers = {"Title": title, "Content-Type": "text/plain; charset=utf-8"}
        if f.get("token"):
            headers["Authorization"] = "Bearer " + f["token"]
        if url:
            headers["Click"] = url
        _post(f["server"].rstrip("/") + "/" + f["topic"].strip("/"), text.encode(), headers, lan=True)
    elif kind == "gotify":
        _post_json(f["server"].rstrip("/") + "/message", {"title": title, "message": text, "priority": 5},
                   {"X-Gotify-Key": f["token"]}, lan=True)
    elif kind == "pushover":
        _post("https://api.pushover.net/1/messages.json",
              urllib.parse.urlencode({"token": f["token"], "user": f["user"], "title": title, "message": text, **({"url": url} if url else {})}).encode(),
              {"Content-Type": "application/x-www-form-urlencoded"})
    elif kind == "telegram":
        _post_json(f"https://api.telegram.org/bot{f['token']}/sendMessage",
                   {"chat_id": f["chat"], "text": f"{title}\n{text}" + (f"\n{url}" if url else "")})
    elif kind == "discord":
        _post_json(f["url"], {"content": f"**{title}**\n{text}" + (f"\n{url}" if url else "")})
    elif kind == "slack":
        _post_json(f["url"], {"text": f"*{title}*\n{text}" + (f"\n{url}" if url else "")})
    else:
        raise RuntimeError("not a destination here")


def _said(uid, did, ok, why=""):
    with _lock:
        d = _load()
        for x in (d.get(uid) or {}).get("dest", []):
            if x.get("id") == did:
                x["last"] = {"at": int(time.time()), "ok": bool(ok), "why": str(why)[:200]}
        _save(d)


def test(uid, did, who=""):
    """A test message to one destination: {ok} or {error}."""
    dest = next((x for x in _dests(uid) if x.get("id") == did), None)
    if not dest:
        return {"error": "no such destination"}
    try:
        said = f"A test from AerieOS{(' for ' + who) if who else ''}: the bell's rows you picked arrive this way."
        _send(dest, "AerieOS can reach you here", [said], rows=[{"kind": "test", "key": "test", "title": "AerieOS can reach you here", "text": said}])
    except Exception as e:                                  # noqa: BLE001 (said to the person, not raised)
        why = _why(e)
        _said(uid, did, False, why)
        return {"error": f"not sent: {why}"}
    _said(uid, did, True)
    return {"ok": True}


def _why(e):
    if isinstance(e, Refused):
        return str(e)
    if isinstance(e, urllib.error.HTTPError):
        return "the address answered with a redirect, which is not followed" if 300 <= e.code < 400 else f"HTTP {e.code}"
    if isinstance(e, urllib.error.URLError):
        return str(e.reason)[:120]
    return f"{type(e).__name__}: {e}"[:160]


# ---- the loop: what is new, held while unchanged, after the quiet window ----------

def _clock(now=None, tz=""):
    """The time as a person reads it: in their own zone where their Profile
    names one, else the controller's."""
    if tz:
        try:
            from zoneinfo import ZoneInfo
            return datetime.datetime.fromtimestamp(time.time() if now is None else now, ZoneInfo(tz)).timetuple()
        except (KeyError, ValueError, OSError, ImportError):     # ZoneInfoNotFoundError is a KeyError
            pass
    return time.localtime(now)


def _in_quiet(q, now=None, tz=""):
    """Whether the person's time is inside the window (from may be past to:
    a window over midnight), in `tz`, their zone, else the controller's."""
    if not q:
        return False
    t = _clock(now, tz)
    cur = t.tm_hour * 60 + t.tm_min
    try:
        fh, fm = (int(x) for x in str(q["from"]).split(":"))
        th, tm = (int(x) for x in str(q["to"]).split(":"))
    except (KeyError, ValueError, TypeError):
        return False
    a, b = fh * 60 + fm, th * 60 + tm
    return (a <= cur < b) if a <= b else (cur >= a or cur < b)


def tick(rows_for, people, base_url="", now=None, zone_of=None):
    """One pass: for each person with a destination, their bell's rows
    (rows_for(uid) -> [{key, kind, title, text, url}]), and to each
    destination that is on the rows of its kinds not sent to it yet,
    outside its quiet window in their own zone (zone_of(uid)), one message;
    the keys sent are kept until their rows leave. Returns how many
    messages went."""
    d = _load()
    sent_n = 0
    for uid in list(d):
        mine = d.get(uid) or {}
        dests = [x for x in mine.get("dest", []) if isinstance(x, dict) and x.get("on", True)]
        if not dests or uid not in people:
            continue
        try:
            rows = [r for r in rows_for(uid) if r.get("key")]
        except Exception:                                   # noqa: BLE001 (one person's rows failing is not the loop's end)
            continue
        keys_now = {r["key"] for r in rows}
        with _lock:
            d = _load()
            sent = (d.get(uid) or {}).setdefault("sent", {})
            for did in list(sent):
                sent[did] = {k: v for k, v in sent[did].items() if k in keys_now}
            _save(d)
        for dest in dests:
            due = [r for r in rows if r.get("kind") in (dest.get("kinds") or KINDS) and r["key"] not in (sent.get(dest["id"]) or {})]
            if not due or _in_quiet(dest.get("quiet"), now, (zone_of(uid) if zone_of else "") or ""):
                continue
            due = due[:MAX_ROWS]
            title = due[0]["title"] if len(due) == 1 else f"AerieOS: {len(due)} things for you"
            lines = [f"{r['title']}: {r['text']}" if r.get("text") else r["title"] for r in due]
            url = (due[0].get("url") or base_url) if len(due) == 1 else base_url
            try:
                _send(dest, title, lines, url, due)
            except Exception as e:                          # noqa: BLE001 (said on the destination's row; tried again next tick)
                _said(uid, dest["id"], False, _why(e))
                continue
            sent_n += 1
            with _lock:
                d = _load()
                s = (d.get(uid) or {}).setdefault("sent", {}).setdefault(dest["id"], {})
                s.update({r["key"]: int(time.time()) for r in due})
                for x in (d.get(uid) or {}).get("dest", []):
                    if x.get("id") == dest["id"]:
                        x["last"] = {"at": int(time.time()), "ok": True, "why": "", "rows": len(due)}
                _save(d)
    return sent_n


def seal_all(again=False):
    """After the install key changed: every secret field sealed again."""
    if not again or not (seal and sealing and sealing()):
        return 0
    n = 0
    with _lock:
        d = _load()
        for mine in d.values():
            for x in (mine.get("dest") or []):
                secret = _secret_names(x.get("kind", ""))
                for k in list(x.get("fields") or {}):
                    if k in secret and x["fields"][k]:
                        v = _open(x["fields"][k])
                        if v:
                            x["fields"][k] = _keep(v)
                            n += 1
        if n:
            _save(d)
    return n


def at_rest():
    """For the Keys page: how many secret fields are kept, and whether each
    is sealed."""
    out = []
    for uid, mine in _load().items():
        for x in (mine.get("dest") or []):
            for k in _secret_names(x.get("kind", "")):
                v = (x.get("fields") or {}).get(k)
                if v:
                    out.append({"uid": uid, "name": x.get("name", ""), "sealed": sealtext.is_sealed(str(v))})
    return out

