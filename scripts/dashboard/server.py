#!/usr/bin/env python3
"""AerieOS dashboard: status, project list and bb macros over HTTP.

Deliberately stdlib-only. This runs inside a container whose whole premise is
that it gets rebuilt often; a dashboard that drags in a web framework would be
one more thing to keep current, and http.server is more than adequate for one
operator on a LAN.

The terminals are AerieOS's own: a websocket at /termws, a pty
here (termws.local) or carried signed to a node's screen relay (termws.node).
"""
import base64
import contextlib
from html import escape as html_escape
import gzip
import datetime
import hashlib
import hmac
import atexit
import collections
import json
import os
import sys
import re
import selectors
import signal
import shlex
import shutil
import socket
import sqlite3
import subprocess
import threading
import traceback
import time

# Beside this file. Imported up here rather than with the modules below,
# because write_json is defined from it before any of those load.
import statefile
import agents
import skillsshipped  # noqa: E402  (scripts/lib, which agents puts on the path after the dashboard's own)
from names import PROJECT_NAME, agent_sessions, claude_session, running_session, tmux_name   # noqa: F401 - re-exported to the modules
import urllib.parse
import urllib.request
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import refusals  # noqa: E402
import libpath  # noqa: E402, F401  (the library on the path: the product's names)
import product  # noqa: E402

HERE = Path(__file__).resolve().parent
WORKSPACE = Path(os.environ.get("WORKSPACE", "/workspace"))
PORT = int(os.environ.get("DASHBOARD_PORT", "7680"))
# A node's screen relay: its terminals and its VMs' screens, on
# the one port its firewall opens to this controller. A node says its own in
# its census; this is what one that has not said listens on.
SCREEN_PORT = 7684

# ---- one login for everything ---------------------------------------------
# One sign-in on a real login page covers the page and its terminals, which
# are websockets on this origin (/termws), so no second port is published.
#
# The cookie is a signed expiry and the sign-in row it names (logins.py), so
# a browser can be signed out from anywhere: the secret lives on the /config
# volume, so a container update does not log every phone out. Basic auth still
# works on every request (curl, aerie capture shot and the tests send it preemptively),
# but no response carries a WWW-Authenticate challenge any more, because the
# challenge is precisely what made browsers pop their own dialog.
SESSION_DAYS = 30
STATE = Path(os.environ.get("DASHBOARD_STATE", "/config"))


def _one_server(state, wait=30):
    """This process is the only server on `state`, held for its whole life
    by a lock on a file there, taken before the version gate, the copy made
    before a migration and the migrations themselves: two servers started on
    one /config (a second container pointed at the same folder, an update
    whose old container had not gone) each ran those and then wrote the same
    files. The one going down is given `wait` seconds. A folder that cannot
    hold a lock (a filesystem with none) is served as before, said once.
    The open file, kept by the caller; exits when another server has it."""
    import fcntl
    try:
        state.mkdir(parents=True, exist_ok=True)
        f = open(state / ".server.lock", "a+")                     # noqa: SIM115 (held for the process's life)
    except OSError as e:
        print(f"dashboard: no lock file in {state} ({e}); starting without the one-server lock", file=sys.stderr, flush=True)
        return None
    end = time.time() + wait
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f
        except BlockingIOError:
            if time.time() >= end:
                print(f"dashboard: another AerieOS server is running on {state} and did not stop within {wait}s. "
                      "Two on one configuration write over each other, so this one stops here: "
                      "stop the other (a second container given the same folder?), then start this again.",
                      file=sys.stderr, flush=True)
                raise SystemExit(75) from None
            time.sleep(0.5)
        except OSError as e:
            print(f"dashboard: {state} takes no lock ({e}); starting without the one-server lock", file=sys.stderr, flush=True)
            return f


# The state's version: its gate, its stamp and its migrations.
import stateversion                                              # noqa: E402


def _session_secret():
    """The key the session cookie is signed with, kept on the state volume.

    Every other read of that volume degrades rather than raises, and this one
    has to as well: it runs at import, so a /config that is missing or
    read-only took the whole dashboard down at startup, where the honest
    outcome is a dashboard that runs and forgets its sessions on restart.
    Basic auth is unaffected either way.

    With an install key it is made from the key and kept nowhere, so
    a copy of /config forges no sign-in; the file an install kept before is
    removed. Taking the key on signs everybody out once.
    """
    p = STATE / "dashboard-secret"
    keyf = Path(os.environ.get("AERIE_SIGNING_SECRET_FILE") or signing.SECRET_FILE)
    try:
        key = keyf.read_bytes().strip()
    except OSError:
        key = b""
    if len(key) >= 16:
        try:
            p.unlink()
        except OSError:
            pass
        return hmac.new(key, f"{product.ORIGIN} session cookies v1".encode(), hashlib.sha256).digest()
    try:
        s = p.read_bytes()
        if len(s) >= 32:
            return s
    except OSError:
        pass
    s = os.urandom(32)
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(s)
    except OSError as e:
        print(f"dashboard: cannot keep the session secret in {STATE} ({e}); "
              "sign-ins will not survive a restart", flush=True)
    return s


def make_token(u, lid=""):
    """A cookie for this account: name, expiry, the sign-in's id and a
    signature over those plus the account's password stamp.

    Stateless: there is no token table to keep. What
    the stamp buys is the revocation such a table would have given: changing a
    password or deleting an account moves it, and every cookie signed against
    the old one stops verifying on the next request. The sign-in's id names
    the row logins.py keeps, which says the browser is signed in
    until it signs out or the cookie runs out; a cookie minted again for the
    same browser (a rename) keeps the id it had.
    """
    exp = str(int(time.time()) + SESSION_DAYS * 86400)
    nm = base64.urlsafe_b64encode(u["name"].encode()).decode().rstrip("=")
    lid = lid or logins.mint(u.get("uid") or "")
    sig = hmac.new(SECRET, f"{u['name']}|{exp}|{lid}|{users.stamp(u)}".encode(),
                   hashlib.sha256).hexdigest()
    return f"{nm}.{exp}.{lid}.{sig}"


def purpose_token(u, purpose, secs, extra=""):
    """A short cookie for one step of signing in: the account, an
    expiry, what it is for, and a signature over those and the password
    stamp, as make_token's. `extra` rides along signed (a remembered
    browser's id)."""
    exp = str(int(time.time()) + secs)
    nm = base64.urlsafe_b64encode(u["name"].encode()).decode().rstrip("=")
    sig = hmac.new(SECRET, f"{purpose}|{u['name']}|{exp}|{extra}|{users.stamp(u)}".encode(),
                   hashlib.sha256).hexdigest()
    return f"{nm}.{exp}.{extra}.{sig}"


def purpose_user(tok, purpose):
    """(account, extra) a purpose_token is for, or (None, ""). Fails closed."""
    parts = str(tok or "").split(".")
    if len(parts) != 4 or not parts[1].isdigit() or int(parts[1]) < time.time():
        return None, ""
    nm, exp, extra, sig = parts
    try:
        name = base64.urlsafe_b64decode(nm + "=" * (-len(nm) % 4)).decode()
    except (ValueError, UnicodeDecodeError):
        return None, ""
    u = users.get(name)
    if not u:
        return None, ""
    want = hmac.new(SECRET, f"{purpose}|{name}|{exp}|{extra}|{users.stamp(u)}".encode(),
                    hashlib.sha256).hexdigest()
    return (u, extra) if hmac.compare_digest(want, sig) else (None, "")


def token_user(tok):
    """The account a cookie is for, or None. Fails closed on everything."""
    parts = str(tok or "").split(".")
    if len(parts) != 4:
        return None
    nm, exp, lid, sig = parts
    if not exp.isdigit() or int(exp) < time.time():
        return None
    try:
        name = base64.urlsafe_b64decode(nm + "=" * (-len(nm) % 4)).decode()
    except (ValueError, UnicodeDecodeError):
        return None
    u = users.get(name)
    if not u:
        return None
    want = hmac.new(SECRET, f"{name}|{exp}|{lid}|{users.stamp(u)}".encode(),
                    hashlib.sha256).hexdigest()
    return {**u, "lid": lid} if hmac.compare_digest(sig, want) else None


# The landing page. Same palette as the dashboard, one job: turn a credential
# into the cookie. autocomplete names are the standard ones so password
# managers offer to fill and to save, which the browser dialog never did
# well on a phone.
# The first-run screen. Same card as the sign-in, so there is one look and one
# place to change it, with the copy and the fields the first account needs.
#
# It is served ONLY while the store holds no accounts, and creating one closes
# it for good. That window is the honest cost of not putting a password in the
# container's environment: until somebody claims the box, whoever reaches the
# port can. Which is why the page says to do it now rather than leaving it to
# be inferred, and why the dashboard refuses everything else until it is done.
SETUP_FIELDS = """  <!--ERR-->
  <fieldset class="moveask">
    <legend>Are you moving a controller here from somewhere else?</legend>
    <label><input type="radio" name="walk" value="fresh"<!--WALKNEW-->> No, this is a new start</label>
    <label><input type="radio" name="walk" value="move"<!--WALKMOVE-->> Yes: its move token is all this asks, and the next page walks you through it. Its accounts arrive with it</label>
    <!--MOVENOW-->
  </fieldset>
  <p class="note">Nobody owns this install yet, and until you make the first account anyone who can reach this page can claim it.
    <a href="/login/restore">Restoring a saved configuration?</a></p>
  <div id="forNew">
  <label for="u">Username</label>
  <input id="u" name="username" autocomplete="username" autocapitalize="none"
    required autofocus>
  <label for="p">Password, at least 8 characters</label>
  <input id="p" name="password" type="password" autocomplete="new-password"
    minlength="8" required>
  <label for="p2">Password again</label>
  <input id="p2" name="password2" type="password" autocomplete="new-password"
    minlength="8" required>
  </div>
  <div id="forMove" hidden>
  <label for="mt">The move token, shown once when the old controller prepared the move</label>
  <input id="mt" name="move_token" type="password" autocomplete="off" spellcheck="false" disabled required>
  <p class="note">Until the move lands, signing in here is the name <b>setup</b> with this token.</p>
  </div>
  <button type="submit" id="setupGo">Create the account</button>
  <script data-cfasync="false">
  (() => {
    const radios = [...document.querySelectorAll("input[name=walk]")];
    const neu = document.getElementById("forNew"), mv = document.getElementById("forMove"), go = document.getElementById("setupGo");
    const show = () => {
      const moving = radios.some(r => r.checked && r.value === "move");
      neu.hidden = moving; mv.hidden = !moving;
      neu.querySelectorAll("input").forEach(i => { i.disabled = moving; });
      document.getElementById("mt").disabled = !moving;
      go.textContent = moving ? "Continue" : "Create the account";
      document.querySelector(".said").textContent = moving ? "Move a controller here" : "Make the first account";
    };
    radios.forEach(r => { r.onchange = show; });
    show();
  })();
  </script>"""

RESTORE_FIELDS = """  <p class="note">A controller with a backup password keeps a sealed copy of its configuration on
    its disks and lets you download one. Pick a copy and give the password, and this install becomes
    that controller: its accounts, nodes, spaces and settings. Nothing else is set up first.</p>
  <!--ERR-->
  <!--FOUND-->
  <!--POOLS-->
  <label for="b">Or a copy you kept (a .bbbackup file)</label>
  <input id="b" name="bundle" type="file">
  <label for="t">The backup password</label>
  <input id="t" name="password" type="password" autocomplete="off" required>
  <button type="submit">Restore it</button>
  <p class="note"><a href="/">Not restoring one: make the first account instead</a>.</p>"""

# On a stick the first run's move door is shut: the
# bundle never lands on the stick, so the disks come first.
STICK_MOVE_FIRST = ("This machine runs from a stick, and a move lands on its disks, never on the stick. Answer yes on the first page "
                    "and give the move token: the next page walks you through the disks, where the spaces go and landing the move, "
                    "in that order. Have the old controller's bundle with you too.")

MOVE_FIELDS = """  <p class="note">A controller prepared to move shows a move token once.
    Give the token here with its bundle, or with the old controller's address while it still
    runs (the bundle is pulled from it, packed at that moment), and this install becomes that
    controller: its accounts, nodes, spaces and settings, with each node checking back in on
    its own. Nothing else is set up first.</p>
  <!--ERR-->
  <label for="t">The move token</label>
  <input id="t" name="token" type="password" autocomplete="off" required>
  <label for="f">The old controller's address, to pull the bundle from it</label>
  <input id="f" name="from" type="url" placeholder="https://aerieos.old.example" autocomplete="off" spellcheck="false">
  <label for="b">...or its bundle, downloaded there (aerieos-move-DATE.aeriemove)</label>
  <input id="b" name="bundle" type="file">
  <button type="submit">Move it here</button>
  <p class="note"><a href="/">Not moving one: make the first account instead</a>.</p>"""

LOGIN_FIELDS = """  <!--ERR-->
  <input type="hidden" name="next" value="<!--NEXT-->">
  <label for="u">Username</label>
  <input id="u" name="username" value="<!--NAME-->" autocomplete="username" autocapitalize="none" required>
  <label for="p">Password</label>
  <input id="p" name="password" type="password" autocomplete="current-password" required>
  <button type="submit">Sign in</button>"""

# The second step of signing in: a code from the authenticator app or
# a recovery code in one field, a passkey by its button where the account has
# one and the browser can, and the browser remembered for 30 days on a tick.
MFA_FIELDS = """  <!--ERR-->
  <input type="hidden" name="next" value="<!--NEXT-->">
  <p class="note">Signing in as <b><!--NAME--></b>: the code your authenticator app shows, or one of your recovery codes.</p>
  <label for="c">Code</label>
  <input id="c" name="code" autocomplete="one-time-code" autocapitalize="none" spellcheck="false" autofocus>
  <label class="tick"><input type="checkbox" name="remember" value="1"> Remember this browser for 30 days</label>
  <button type="submit">Continue</button>
  <button type="button" id="pk" class="alt" data-has="<!--PASSKEYS-->" hidden>Use a passkey</button>
  <p class="note"><a href="/logout">Sign in as someone else</a></p>
  <script data-cfasync="false">
  (() => {
    const b = document.getElementById("pk");
    if (!b || b.dataset.has !== "1" || !window.PublicKeyCredential) return;
    b.hidden = false;
    const u8 = s => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4)), c => c.charCodeAt(0));
    const b64 = a => btoa(String.fromCharCode(...new Uint8Array(a))).replace(/\\+/g, "-").replace(/\\//g, "_").replace(/=+$/, "");
    const said = t => { let e = document.querySelector(".err"); if (!e) { e = document.createElement("p"); e.className = "err";
      b.form.querySelector("input[name=next]").after(e); } e.textContent = t; };
    const post = body => fetch("/login/passkey", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(body)}).then(r => r.json());
    b.onclick = async () => {
      try {
        const ch = await post({action: "challenge"});
        if (ch.error) throw new Error(ch.error);
        const c = await navigator.credentials.get({publicKey: {challenge: u8(ch.challenge), rpId: location.hostname,
          allowCredentials: ch.ids.map(id => ({type: "public-key", id: u8(id)})), userVerification: "preferred", timeout: 60000}});
        const r = await post({action: "verify", id: b64(c.rawId), client: b64(c.response.clientDataJSON),
          auth: b64(c.response.authenticatorData), sig: b64(c.response.signature),
          remember: b.form.querySelector("[name=remember]").checked, next: b.form.querySelector("[name=next]").value});
        if (r.error) throw new Error(r.error);
        location.href = r.next || "/";
      } catch (e) { said(e.name === "NotAllowedError" ? "The passkey was not used: try again, or type a code." : String(e.message || e)); }
    };
  })();
  </script>"""

# The page an account whose role requires a second factor meets before
# anything else: the authenticator's QR and secret, its first code, the
# recovery codes once; or a passkey where the browser can make one.
SETUP_2FA_FIELDS = """  <p class="note">Signing in as <b><!--NAME--></b>: a role of yours requires a second factor. Scan the code with an authenticator app (or type the secret), then the code it shows.</p>
  <div id="qr" class="qr"></div>
  <p class="note" id="sec"></p>
  <label for="c">Code</label>
  <input id="c" autocomplete="one-time-code" inputmode="numeric" autocapitalize="none">
  <button type="submit">Turn it on</button>
  <button type="button" id="pk" class="alt" hidden>Use a passkey instead</button>
  <div id="rc" hidden><p class="note">Your recovery codes, shown once: each signs you in once if your app or passkey is lost. Keep them somewhere safe.</p><pre id="codes"></pre><a class="go" href="/">Continue</a></div>
  <p class="note"><a href="/logout">Sign out</a></p>
  <script data-cfasync="false">
  (() => {
    const f = document.querySelector("form"), $ = id => document.getElementById(id);
    const api = body => fetch("/api/profile", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(body)}).then(r => r.json());
    const said = t => { let e = document.querySelector(".err"); if (!e) { e = document.createElement("p"); e.className = "err";
      f.querySelector(".head").after(e); } e.textContent = t; };
    const done = codes => { [...f.children].forEach(el => { if (!el.matches(".head, #rc, script")) el.hidden = true; });
      $("rc").hidden = false; $("codes").textContent = (codes || []).join("\\n"); };
    api({action: "2fa-totp-begin"}).then(r => { $("qr").innerHTML = r.qr || ""; $("sec").textContent = "Secret: " + (r.secret || ""); });
    f.onsubmit = async e => { e.preventDefault();
      const r = await api({action: "2fa-totp-confirm", code: $("c").value});
      r.error ? said(r.error) : done(r.recovery); };
    if (window.PublicKeyCredential) {
      const b = $("pk"); b.hidden = false;
      const u8 = s => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4)), c => c.charCodeAt(0));
      const b64 = a => btoa(String.fromCharCode(...new Uint8Array(a))).replace(/\\+/g, "-").replace(/\\//g, "_").replace(/=+$/, "");
      b.onclick = async () => { try {
        const o = await api({action: "2fa-passkey-begin"});
        const c = await navigator.credentials.create({publicKey: {challenge: u8(o.challenge), rp: {name: "AerieOS", id: location.hostname},
          user: {id: u8(o.user), name: o.name, displayName: o.name}, pubKeyCredParams: [{type: "public-key", alg: -7}],
          authenticatorSelection: {residentKey: "preferred", userVerification: "preferred"}, attestation: "none", timeout: 60000,
          excludeCredentials: (o.exclude || []).map(id => ({type: "public-key", id: u8(id)}))}});
        const r = await api({action: "2fa-passkey-add", name: "passkey", client: b64(c.response.clientDataJSON), att: b64(c.response.attestationObject)});
        r.error ? said(r.error) : done(r.recovery);
      } catch (e) { said(e.name === "NotAllowedError" ? "The passkey was not made: try again, or use the app." : String(e.message || e)); } };
    }
  })();
  </script>"""

# What this install calls itself where it shows its name: the container is
# the edition, the AI workshop alone, and a machine of its own is the product.
PRODUCT = product.NAME if os.environ.get("AERIE_INSTALL", "") == "bare-metal" else product.EDITION


def _host_is_name(host):
    """Whether a hostname says nothing the title beside it does not: the
    product's slug, an earlier one, or the title itself in a host's
    spelling (letters and digits alone, any case)."""
    def plain(x):
        return re.sub(r"[^a-z0-9]", "", str(x or "").lower())
    return plain(host) in {plain(w) for w in (PRODUCT, product.NAME, product.SLUG, *product.EARLIER_SLUGS) if w}

LOGIN_HTML = """<!doctype html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<meta name="theme-color" content="#0f192e">
<title><!--PRODUCT-->: <!--TITLE--></title>
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<style>
  /* The Default scheme's tokens, its dark half, and nothing a person picked:
     nobody is signed in yet, so the page wears AerieOS's own colors
     whatever this browser kept (the operator, 17 Oct). Derived the way the
     dashboard derives them (index.html :root): the lit fill from the second
     color, the sunk field from the panel. */
  :root{
    --bg:#0f192e; --panel:#28354f; --line:#506995; --ink:#edf4ff;
    --dim:#b2c2db; --accent:#00c1fd; --bad:#f8524a; --note:#ff8f4a;
    --deep:#99562c; --deep:color-mix(in srgb, var(--note), #000000 40%);
    --deep-edge:#db7b40; --deep-edge:color-mix(in srgb, var(--note), #000000 14%);
    --sunk:#1d2639; --sunk:color-mix(in srgb, var(--panel), #000000 28%);
    --display:"Segoe UI Variable Display","SF Pro Display",Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
    --r:6px;
  }
  .moveask{margin:0 0 12px;padding:10px 12px;border:1px solid var(--line);border-radius:var(--r);display:flex;flex-direction:column;gap:8px}
  .moveask legend{padding:0 6px;color:var(--ink);font-weight:600}
  .moveask label{display:flex;gap:8px;align-items:baseline;margin:0;color:var(--ink);font-weight:400}
  .moveask input{width:auto;margin:0;flex:0 0 auto;min-height:0}
  .moveask .note{margin:0}
  *{box-sizing:border-box}
  /* dvh, not vh: on a phone `vh` resolves against the LARGE viewport (the
     page as it would be with the URL bar retracted), so min-height:100vh
     made the body taller than the visible area and the page scrolled to
     reach nothing. dvh tracks the bar as it comes and goes; vh stays first
     as the fallback for browsers that do not know dvh.
     `safe center` keeps the top of the card reachable if a soft keyboard
     ever leaves less room than the card needs, the same rule the
     dashboard's own dialogs use.
     The document itself never scrolls (B837: the page still scrolled on the
     operator's phone in Firefox, though it fitted): the body is the one
     scroller, the height of what is on show, and it scrolls only when what
     it holds is taller, a keyboard up over a short screen. */
  html{background:var(--bg);height:100%;overflow:hidden}
  body{margin:0;height:100vh;height:100dvh;padding:16px;position:relative;overflow-x:hidden;overflow-y:auto;overscroll-behavior:contain;
    display:flex;flex-direction:column;align-items:center;justify-content:safe center;gap:18px;
    color:var(--ink);background:var(--bg);
    font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
  /* The ground: a drafting grid in the line color, fading out from the
     middle, under two slow glows, the accent's behind the card and the
     second color's below it. Behind everything and never pressed. */
  body::before,body::after{content:"";position:fixed;inset:0;pointer-events:none;z-index:0}
  body::before{
    background-image:
      linear-gradient(color-mix(in srgb, var(--line) 34%, transparent) 1px, transparent 1px),
      linear-gradient(90deg, color-mix(in srgb, var(--line) 34%, transparent) 1px, transparent 1px),
      linear-gradient(color-mix(in srgb, var(--line) 16%, transparent) 1px, transparent 1px),
      linear-gradient(90deg, color-mix(in srgb, var(--line) 16%, transparent) 1px, transparent 1px);
    background-size:96px 96px,96px 96px,24px 24px,24px 24px;
    background-position:center center;
    -webkit-mask-image:radial-gradient(ellipse 70% 62% at 50% 46%, #000 30%, transparent 100%);
    mask-image:radial-gradient(ellipse 70% 62% at 50% 46%, #000 30%, transparent 100%)}
  body::after{inset:-20%;
    background:
      radial-gradient(34% 30% at 46% 40%, color-mix(in srgb, var(--accent) 17%, transparent), transparent 70%),
      radial-gradient(30% 26% at 60% 66%, color-mix(in srgb, var(--note) 13%, transparent), transparent 70%);
    animation:drift 26s ease-in-out infinite alternate}
  @keyframes drift{from{transform:translate3d(-2%,-1.5%,0) rotate(-2deg)}to{transform:translate3d(2%,1.5%,0) rotate(2deg)}}
  @media(prefers-reduced-motion:reduce){ body::after{animation:none} }
  /* The one panel, a little glass over the grid: its top edge carries the
     two colors the page is drawn in. border-box, or the padding and border
     are added to the width and it wanted 398px on a 390px phone. */
  form{position:relative;z-index:1;width:min(360px,100%);padding:30px 28px 26px;
    display:flex;flex-direction:column;gap:6px;
    background:color-mix(in srgb, var(--panel) 88%, transparent);
    -webkit-backdrop-filter:blur(10px);backdrop-filter:blur(10px);
    border:1px solid color-mix(in srgb, var(--line) 80%, transparent);border-radius:calc(var(--r) * 2);
    box-shadow:0 1px 0 rgba(255,255,255,.04) inset,0 24px 64px rgba(0,0,0,.45),0 2px 10px rgba(0,0,0,.25);
    animation:rise .5s cubic-bezier(.2,.8,.2,1) both}
  form::before{content:"";position:absolute;left:18px;right:18px;top:-1px;height:2px;border-radius:2px;
    background:linear-gradient(90deg, transparent, var(--accent) 22%, var(--note) 78%, transparent)}
  @keyframes rise{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
  @media(prefers-reduced-motion:reduce){ form{animation:none} }
  .head{display:flex;flex-direction:column;align-items:center;gap:10px;margin:0 0 16px;text-align:center}
  .mark{width:52px;height:52px;display:grid;place-items:center;border-radius:14px;
    background:color-mix(in srgb, var(--accent) 12%, var(--sunk));
    border:1px solid color-mix(in srgb, var(--accent) 35%, transparent);
    box-shadow:0 0 28px color-mix(in srgb, var(--accent) 22%, transparent)}
  .mark svg{width:32px;height:32px;color:var(--accent)}
  h1{margin:0;font:600 22px/1.2 var(--display);letter-spacing:-.01em}
  .said{margin:0;color:var(--dim);font-size:13px}
  label{font-size:12px;color:var(--dim);margin-top:8px}
  /* 16px in the fields: anything smaller and iOS zooms the page into the
     one that has the focus, and this page cannot zoom back. */
  input{width:100%;min-height:42px;padding:9px 12px;background:var(--sunk);color:var(--ink);
    border:1px solid var(--line);border-radius:var(--r);font:16px/1.3 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
    transition:border-color .15s,box-shadow .15s}
  input:focus{outline:none;border-color:var(--note);box-shadow:0 0 0 3px color-mix(in srgb, var(--note) 28%, transparent)}
  /* The one filled button, the deep fill with the ink on it, as every
     filled surface in the dashboard is. */
  button{margin-top:18px;min-height:44px;padding:10px;border-radius:var(--r);cursor:pointer;
    background:var(--deep);border:1px solid var(--deep-edge);color:var(--ink);
    font:600 15px/1.2 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;transition:background .15s,transform .05s}
  button:hover{background:color-mix(in srgb, var(--note), #000000 30%)}
  button:active{transform:translateY(1px)}
  button:focus-visible{outline:none;box-shadow:0 0 0 3px color-mix(in srgb, var(--note) 35%, transparent)}
  .err{margin:0 0 4px;padding:8px 10px;border-radius:var(--r);font-size:13px;color:var(--bad);
    background:color-mix(in srgb, var(--bad) 10%, transparent);border:1px solid color-mix(in srgb, var(--bad) 35%, transparent)}
  .note{color:var(--dim);font-size:13px;margin:0 0 6px}
  .note b{color:var(--ink)}
  .note a{color:var(--note)}
  label.tick{display:flex;gap:8px;align-items:center;margin-top:12px;color:var(--dim);font-size:13px}
  /* The installer's card: what a disk holds under its name, and the lines
     of the job that lays it out. */
  .moveask label .note{display:block}
  /* ...wider than the sign-in's, for a disk's name and what it holds on a
     line each, and still: it asks again by itself every few seconds while
     it waits, and a card that rose each time would never sit. */
  form[action="/install"]{width:min(520px,100%);animation:none}
  .tail{margin:6px 0 10px;padding:8px 10px;list-style:none;border-radius:var(--r);background:var(--sunk);
    color:var(--dim);font:12px/1.5 ui-monospace,monospace;overflow-wrap:anywhere}
  label.tick input{width:auto;margin:0}
  button.alt{background:transparent;border-color:var(--line);color:var(--ink);font-weight:500;margin-top:10px}
  .qr{display:flex;justify-content:center;margin:6px 0}
  .qr svg{width:180px;height:180px;border-radius:4px}
  pre#codes{font:14px/1.6 ui-monospace,monospace;color:var(--ink);background:var(--panel);padding:10px;border-radius:var(--r)}
  a.go{display:block;text-align:center;margin-top:12px;color:var(--note)}
  .banner{position:fixed;top:0;left:0;right:0;padding:6px 12px;font-size:13px;text-align:center;
    color:var(--ink);background:var(--panel);border-bottom:1px solid var(--line)}
  .banner a{color:var(--note)}
</style></head><body>
<!--BANNER-->
<form method="post" action="<!--ACTION-->">
  <div class="head">
    <span class="mark"><svg viewBox="0 0 32 32" aria-hidden="true">
  
  <g fill="currentColor">
    <path d="M16 3 Q11 11 2 27 Q9 23.5 12.2 19.5 L16 23 Z"/>
    <path d="M16 3 Q21 11 30 27 Q23 23.5 19.8 19.5 L16 23 Z" opacity=".62"/>
    <path d="M16 23 L13.2 27.5 Q16 29.6 18.8 27.5 Z"/>
  </g>
    </svg></span>
    <h1><!--PRODUCT--></h1>
    <p class="said"><!--SAID--></p>
  </div>
  <!--FIELDS-->
</form>
<script data-cfasync="false">
  // What the dashboard kept of the pages it read, for whoever was signed in
  // on this tab before (page-state.js getLast): nobody who signs in here
  // next is shown any of it.
  try{ Object.keys(sessionStorage).filter(k => k.indexOf("bb.last") === 0).forEach(k => sessionStorage.removeItem(k)); }catch(e){ /* private mode */ }
  const n = new URLSearchParams(location.search).get("next");
  const f = document.querySelector('[name=next]');
  if (f && n && /^\\/(?![\\/\\\\])[^\\x00-\\x1f\\x7f\\\\]*$/.test(n)) f.value = n;
  if (document.getElementById("u")?.value) document.getElementById("p")?.focus();
</script>
</body></html>
"""
LOGIN_HTML = LOGIN_HTML.replace("<!--PRODUCT-->", PRODUCT)

# Every command the UI can run and every key it can press, by name, and the
# operator's own command lists: macros.py.


# Where Claude Code keeps transcripts: one directory per working directory,
# with the path's slashes turned into dashes, holding one .jsonl per session.
CLAUDE_PROJECTS = Path(
    os.environ.get("BUILDER_HOME", str(Path.home()))) / ".claude" / "projects"


# Every request body here is a handful of short JSON fields. Anything larger is
# a mistake or a probe, and reading it into memory unbounded helps neither.
MAX_BODY = 64 * 1024
# The bodies that may be larger, by path. A route's own cap is its line of
# ROUTES, added to this where the routes are; an agent's posts come in by a
# door of their own and are no route, so theirs are here. An agent's log
# post batches chunks up to 40 kB and then adds a whole chunk of up to 32 kB,
# characters json.dumps may spell six bytes each, so a post could pass 64 kB,
# and one refused as too large was retried for good, holding its job in the
# agent's count and refusing every update as busy (j_cdcb12b7, a phone
# screenshot, held from 4 to 6 Oct).
MAX_BODY_FOR = {"/api/v1/agent/log": 512 * 1024,
                # A keystore a node made or wrapped, as base64 (signing.RESULT).
                "/api/v1/agent/signing-result": 3 * 1024 * 1024}

# One field out of a request body, read the one way here and in every
# module a handler calls into (fields.py).
from fields import field                                         # noqa: E402
# Where a request's time goes, named part by part (timing.py).
import timing                                                    # noqa: E402


# The one implementation, in statefile.py, along with the file lock that makes
# a read-modify-write safe against the OTHER writer, a `aerie` invocation, which
# is a different process. Kept as a name here because thirty-odd call sites and
# every configure() injection already say write_json.
write_json = statefile.write_json


# One lock for every read-modify-write of a state file. The revision the
# layout carries is what lets two browsers share a strip without fighting;
# two saves reading the same file and both stamping rev+1 handed both pages
# the same number, and each then took the other's writes for its own and
# skipped them. Coarse on purpose: these are tiny files and rare writes.
_state_lock = threading.Lock()

# ---- what the page keeps here ---------------------------------------------------
# Each account's tab strip and panes: layout.py.
import layout                                                    # noqa: E402

# ...and what each account has put away from its bell: bellseen.py.
import bellseen                                                  # noqa: E402
import bellwords                                                 # noqa: E402

# ...and what the page has said to each account, kept: notices.py.
import notices                                                   # noqa: E402
import troubles                                                  # noqa: E402
# Scheduled scripts: an administrator's cron, kept in the state and
# never on the share.
import schedules                                                # noqa: E402
# ...and a space's own, of its named actions: spaceschedules.py.
import spaceschedules                                           # noqa: E402
# ...and AerieOS's own docs, read on the Help page: helpdocs.py.
import helpdocs                                                  # noqa: E402


def run(cmd, cwd=None, timeout=120, env=None, split_err=False, register=None):
    # split_err=True keeps stdout in `out` and stderr in `err`, for the one
    # caller class that must not mistake a warning for real output (the
    # ls-remote emptiness check: ssh's first-contact "Permanently added ..."
    # note lands on stderr and made an empty repo look non-empty). The
    # default stays combined, which is what every log-oriented caller wants.
    # register: hand the caller the process, so a long job can be interrupted.
    # It gets its own process group with it, because stopping an install means
    # stopping the curl or the tar it is waiting on, not only the shell.
    try:
        p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, env=env,
                             start_new_session=register is not None)
    except FileNotFoundError as e:
        return {"cmd": shlex.join(cmd), "code": 127, "out": str(e), "err": ""}
    if register:
        register(p)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        # Ended with what it started where it leads its own group, and never
        # waited on past this: a grandchild holding the pipe kept the wait
        # that followed the kill going long after the timeout it reported.
        import jobs as _jobs                                 # noqa: PLC0415 (loaded far below; this runs after)
        _jobs.end(p, grouped=register is not None)
        return {"cmd": shlex.join(cmd), "code": 124,
                "out": f"timed out after {timeout}s", "err": ""}
    finally:
        if register:
            register(None)
    out, err = out or "", err or ""
    if not split_err:
        out, err = out + err, ""
    return {"cmd": shlex.join(cmd), "code": p.returncode, "out": out, "err": err}


def version_payload(name):
    """The Artifacts view's version block, plus what a window move would cost
    here. One function so every answer the tab gets carries the same warning:
    the staged line is drawn from whichever of them came back last."""
    cost = window_cost(name)
    # {tag: {url, error, forge}} of the forge releases Release made, for the row's link.
    rel = forgerelease.kept(name)
    return (version.payload(name) | ({"window_cost": cost} if cost else {})
            | ({"forge_releases": rel} if rel else {}))


def window_cost(name):
    """What a bump of this project that moves the compatibility window
    would cost the others, or {}.

    Only one project can answer yes: the one whose checkout IS AerieOS,
    because its version is the compatibility window (its minor before 1.0,
    its major from it: nodes.agent_window). What that window still
    holds, now the environment block is assembled per session and cannot be
    from another one, is a node's AGENT: bump the minor and every
    node running an agent from the old window holds its projects until that
    agent is updated. Sessions on them end. Said before the button is pressed
    rather than after; the test is the two files that move the window,
    not a project's name.
    """
    try:
        here = WORKSPACE / name
        if not (version.repofiles.find(here, "version-stamp")
                and any((here / "scripts" / "agent" / n).is_file()
                        for n in ("main.py", *(f"{s}-agent.py" for s in product.EARLIER_SLUGS)))):
            return {}
    except OSError:
        return {}
    # Every project bound to a node that runs an agent: after the bump that
    # agent is from the previous window until it is updated.
    live = {n["id"] for n in nodes.node_list(all=True) if n.get("kind") == "agent"}
    held = []
    try:
        for d in sorted(WORKSPACE.iterdir()):
            if not d.is_dir() or (d / IGNORE_MARKER).exists():
                continue
            if ((prefs.get(d.name) or {}).get("node") or "") in live:
                held.append(d.name)
    except OSError:
        return {}
    if not held:
        return {}
    # ...and which parts of the version move it: the minor too, before 1.0.
    return {"window": nodes.agent_window(nodes.agent_file()["version"]), "projects": held,
            "parts": list(nodes.window_moves(nodes.agent_file()["version"]))}


def node_holds(reap=False):
    """{node id: why} for every agent node no session may start on right
    now: its agent is from another compatibility window than this
    controller ships, or its store holds no coding agent at all
    (nodeagents.py). The half of a project's hold that is its node's. Being merely behind is not here: inside a window an
    older agent keeps its sessions and starts new ones, and takes no job
    but its own update, which the controller sends once the node is idle
    (nodes.agent_stale, nodes.auto_update). reap: only what ends a running session
    (nodeagents.holds)."""
    out = {}
    if NODES_DOWN:
        return out
    for n in nodes.node_list():
        if n["kind"] == "agent" and nodes.agent_gap(n):
            out[n["id"]] = nodes.agent_stale(n)
    out.update(nodeagents.holds(reap))
    return out


def compat_holds(reap=False):
    """{project: why} for every project no Claude session may run on right
    now, which means one thing: its node's agent is from
    another compatibility window. Per project on purpose, because another
    project's node being out of window is that project's problem and this
    one's button stays live."""
    out = {}
    holds = node_holds(reap)
    pp = prefs.all_projects()
    try:
        dirs = [d for d in WORKSPACE.iterdir() if d.is_dir()]
    except OSError:
        return out
    for d in dirs:
        # The block's window went with the block: what a session
        # is told is assembled per session now, so there is no copy to be from
        # another window. A node's agent still can be, and that is this.
        why = holds.get((pp.get(d.name) or {}).get("node") or "", "")
        if why:
            out[d.name] = why
    return out


# How often the sweep below runs. Settable only so the suite need not wait
# half a minute to see a session end.
COMPAT_SWEEP_S = float(os.environ.get("AERIE_COMPAT_SWEEP") or 30)


def compat_reap_once():
    """End the Claude sessions running on a held project (compat_holds), here
    and on the nodes. Returns the names ended.

    This is the other half of the window's promise: a controller that moved
    its minor may have changed what the block says and what the agent
    understands, so a conversation started under the old window is running
    on a map that is now wrong, and it is ended rather than left to act on
    it. Inside a window nothing here fires: an update to the block or the
    agent that keeps the window leaves every session running. Run once at
    start, which is the moment after a controller update, and on a timer
    after that for a window that moves under a running server (a bump
    landing on a `aerie dashboard dev` restart, a node enrolled behind)."""
    holds = compat_holds(reap=True)
    if not holds:
        return []
    wanted = {n: why for p, why in holds.items() for n in agent_sessions(p)}
    ended = []
    for s in tmux_sessions():
        why = wanted.get(tmux_base(s["name"]))
        if not why:
            continue
        r = run(["tmux", "kill-session", "-t", "=" + s["name"]], timeout=10)
        tmux_forget()
        if r["code"] == 0:
            ended.append(s["name"])
            print(f"dashboard: compat: ended {s['name']} ({why})", flush=True)
    if not NODES_DOWN:
        for nid, (nname, sess) in nodes.node_sessions().items():
            for s in sess:
                real = str(s.get("name") or "")
                why = wanted.get(tmux_base(real))
                if not why:
                    continue
                nodes.session_kill(nid, real)
                ended.append(real)
                print(f"dashboard: compat: ending {real} on {nname} ({why})", flush=True)
    return ended


# The log policy on a clock: the days were applied at
# boot and at Apply only, so a controller up for weeks kept what had fallen
# past them, and its live files grew without bound. Every hour: the earlier
# generations and the CI runs past the days, a live file past its ceiling,
# the job logs past theirs, the job rows and the audit past theirs.
LOG_SWEEP_EVERY = 3600


def _kube_watch_loop():
    """The spaces' Kubernetes environments looked at every minute:
    one stuck or short is the bell's Active row until it is not."""
    while True:
        time.sleep(kubeview.WATCH_S)
        try:
            kubeview.watch_once(kube.all_spaces())
        except Exception as e:                                                    # noqa: BLE001
            print(f"[kube-watch] {type(e).__name__}: {e}", flush=True)


def log_sweep_loop():
    while True:
        time.sleep(LOG_SWEEP_EVERY)
        try:
            r = logs.sweep()
            r["job_logs"] = nodes.prune_job_logs()
            r["job_rows"] = nodes.prune_jobs()
            r["job_secrets"] = nodes.forget_secrets()
            r["audit"] = db.prune_audit()
            r["conversations"] = _archive_conversations()
            unlocks.sweep()
            if any(r.values()):
                print(f"dashboard: log sweep: {', '.join(f'{k} {v}' for k, v in r.items() if v)}", flush=True)
        except Exception as e:                                # noqa: BLE001 (the loop outlives one bad pass)
            print(f"dashboard: log sweep skipped: {type(e).__name__}: {e}", flush=True)


def _archive_conversations():
    """Every account's conversations on every space given their place in the
    archive (transcripts.archive_all), from the hourly sweep: each account's
    own folders only; then each account's archive trimmed to the size the
    Conversations setting gives. The count newly archived."""
    try:
        here = sorted(WORKSPACE.iterdir()) if WORKSPACE.is_dir() else []
    except OSError:
        here = []
    names = [d.name for d in here if _listed(d, projects.busy_name())] + list(repos.empty_keys())
    uids = [u["uid"] for u in users.all_users() if u.get("uid")]
    n = transcripts.archive_all(uids, names)
    gone = transcripts.trim_all(uids, names, settings.get("conv_archive_gb"), settings.get("conv_archive_days"))
    if gone:
        print(f"dashboard: conversations: {gone} let go of, the archive over its size", flush=True)
    return n


def _archive_conversations_safely():
    try:
        n = _archive_conversations()
        if n:
            print(f"dashboard: conversations: {n} archived", flush=True)
    except Exception as e:                                # noqa: BLE001 (a sweep must not take the start with it)
        print(f"dashboard: conversations: archive skipped: {type(e).__name__}: {e}", flush=True)


def _compat_loop():
    while True:
        try:
            compat_reap_once()
        except Exception as e:        # noqa: BLE001 (a sweeper must not die)
            print(f"dashboard: compat: {e}", flush=True)
        time.sleep(max(1.0, COMPAT_SWEEP_S))


# What a new project may be called. It becomes a directory under /workspace and
# part of a tmux session name, so it gets the strictest charset here: one path
# segment, starting with a letter or digit, which also rules out dotfiles
# and `..`. Where a clone may come from is forges.URL, next door: the
# same allowlist reasoning (`git clone` accepts transports a browser form must
# never reach, like `ext::`, which runs commands) applied to more than one host.

# The builder user's ssh directory. Overridable through BUILDER_HOME for the
# same reason CLAUDE_PROJECTS is: the tests point it at a scratch home, and
# nothing they write may land in the real one.
SSH_DIR = Path(os.environ.get("BUILDER_HOME", str(Path.home()))) / ".ssh"


def agent_keys():
    """[{name, pub}] for every key the shielded agent holds.

    ssh-add -L prints the *public* halves, the one part of a shielded key
    that is meant to be shown around. The name is the key's comment (the
    filename it was loaded from), sanitized to the same charset as a project
    name because it becomes a filename and a host alias here. A key whose
    comment does not survive that is skipped, not mangled: it cannot be
    addressed unambiguously, and these names face the operator.
    """
    r = run(["ssh-add", "-L"], timeout=10)
    if r["code"] != 0:
        return []                         # no agent, or an empty one
    keys = []
    for line in r["out"].splitlines():
        parts = line.split(None, 2)
        if len(parts) < 2 or not parts[0].startswith(("ssh-", "ecdsa-", "sk-")):
            continue
        name = os.path.basename(parts[2].strip()) if len(parts) > 2 else ""
        if PROJECT_NAME.fullmatch(name) and name not in {k["name"] for k in keys}:
            keys.append({"name": name, "pub": line.strip()})
    return keys


def gh_authed():
    """Whether git-over-https can authenticate, i.e. whether a PAT is wired up.

    Asked of gh rather than the environment, because gh is what actually
    answers the credential prompt (`gh auth setup-git` at startup): this is
    true exactly when an https remote will work, which only a `gh auth login`
    typed in a shell makes so. `gh auth token` is offline and instant;
    `gh auth status` phones home.
    """
    return run(["gh", "auth", "token"], timeout=10)["code"] == 0


def ensure_deploy_alias(name, pub, host):
    """A per-repo ssh alias for one agent key on one host, created
    idempotently; returns the alias.

    Why an alias at all: deploy keys are scoped to a single repository, and
    ssh offers every agent key in order: the host authenticates the first
    valid one and then refuses the repo it does not belong to. The fix is
    IdentitiesOnly plus an IdentityFile naming the *public* half, which acts
    purely as a selector for the agent key (the private half stays shielded).

    The host is in the alias because one key can serve two of them: the same
    ed25519 on GitHub and on the Gitea in the cupboard is two different
    HostName lines, and an alias named after the key alone could only ever
    carry one of them.

    Everything written lives in a namespace of our own (bb_<name>.pub and
    Host bb-<name>-<host>), so a .pub or an alias the operator maintains by
    hand is never touched, and rewriting ours is always safe.

    The lock makes the check-then-append on ~/.ssh/config actually atomic:
    two concurrent requests using the same key would otherwise both miss the
    marker and both append the block. ssh would still behave (first match
    wins), but "idempotent" should not mean "single-threaded".
    """
    alias = f"bb-{name}-{forges.slug(host)}"
    with _ssh_lock:
        return _ensure_deploy_alias(alias, name, pub, host)


_ssh_lock = threading.Lock()


def _ensure_deploy_alias(alias, name, pub, host):
    SSH_DIR.mkdir(mode=0o700, exist_ok=True)
    pub_path = SSH_DIR / f"bb_{name}.pub"
    try:
        current = pub_path.read_text()
    except OSError:
        current = None
    if current != pub + "\n":
        pub_path.write_text(pub + "\n")
    cfg = SSH_DIR / "config"
    # The marker carries the alias, not the key: one key on two hosts is two
    # blocks, and a marker naming only the key would write the first and call
    # the second already done.
    # Under today's slug, or the one a block written before has.
    markers = [f"# {s}:deploy-key:{alias}" for s in (product.SLUG, *product.EARLIER_SLUGS)]
    marker = markers[0]
    try:
        have = cfg.read_text()
    except OSError:
        have = ""
    if not any(m in have for m in markers):
        hostname, _, port = host.partition(":")
        block = (f"\n{marker}\nHost {alias}\n"
                 f"    HostName {hostname}\n"
                 + (f"    Port {port}\n" if port.isdigit() else "")
                 + f"    IdentityFile {pub_path}\n"
                 f"    IdentitiesOnly yes\n")
        with open(cfg, "a") as f:
            f.write(block)
        os.chmod(cfg, 0o600)
    return alias


def _remote_host(remotes):
    """The real host behind the first remote in `git remote -v` output.

    Not the host as written: the standard multi-deploy-key setup (including
    the bb- aliases this dashboard's own clone and link flows write) hides
    the server behind a ~/.ssh/config Host alias, so the URL says `bb-key-x`
    and only that file knows what it stands for. forges.host_of resolves it
    with `ssh -G`, which reads the config and touches no network.
    """
    for line in remotes.splitlines():
        parts = line.split()
        if len(parts) >= 2 and forges.parse(parts[1]):
            return forges.host_of(parts[1])
    return ""


# A directory holding this file is not a project: not listed, not offered a
# Claude session, not counted. Written by the container into its own paths
# under the projects share, and by hand for anything else.
IGNORE_MARKER = ".bbignore"


def _session_nodes(name):
    """One row per node the project works on, for the chooser a Claude press
    opens when there is more than one: where a session there would
    stand (node or refused, with the why), the node's boot for the tab, and
    what the machine has and how busy it is, so the pick is a read. A
    project on one node gets its one row too, so its chooser says what that
    machine has as well; [] for a project on none."""
    p = prefs.get(name) or {}
    set_ = p.get("nodes") or ([p["node"]] if p.get("node") else [])
    if not set_:
        return []
    out = []
    for nid in set_:
        t = session_target(name, claude=True, node=nid)
        n = nodes.node(nid) or {}
        rep = n.get("reported") or {}
        out.append({"id": nid, "name": n.get("name") or t.get("name") or nid,
                    "where": t["where"], "why": t.get("why") or "", "boot": t.get("boot") or "",
                    "sample": rep.get("sample") or {}, "gpu": rep.get("gpu") or "",
                    "tools": sorted((rep.get("toolchains") or {}).keys())[:6],
                    # The coding agents installed there, which the chooser
                    # offers a session of (the table's first it offers
                    # whether it is or not, and says what is missing).
                    "agents": agents.installed_on(rep)})
    return out


def _session_at(name):
    t = session_target(name, claude=True)
    if t["where"] == "node":
        # The node's boot, for the page to stamp into a terminal's URL in
        # place of this container's: bb-tty on the node compares against the
        # node's own run, and a tab carrying the controller's boot was
        # refused there as "from before the container restarted" on every
        # connection, a loop nobody could end from the Sessions card,
        # because the session never started.
        return {"session_at": t["name"], "session_why": "",
                # ...and its id, which is what the page asks its own Claude
                # sign-ins about: a login is one account's on one node.
                "session_node": t["id"],
                "session_boot": t.get("boot") or ""}
    if t["where"] == "refused":
        return {"session_at": t["name"], "session_why": t["why"], "session_node": "", "session_boot": "",
                # A wait that passes on its own (a node reconnecting after a
                # restart, a mount landing after boot): drawn quietly.
                "session_waiting": bool(t.get("waiting"))}
    return {"session_at": "", "session_why": "", "session_node": "", "session_boot": ""}


def _row_git_ready(base, over):
    """Whether a commit on this project would carry an author, for one row."""
    g = users.identity_over(base, over)
    return bool(g["name"] and g["email"])


# What git says of each project, kept until what it depends on moves:
# three git forks per project on every /api/status, about sixty a poll on a
# controller with twenty projects, and the status poll at 1.3s on average.
# Keyed on what .git/HEAD says and .git/config's size and time: a branch
# switch rewrites HEAD and a remote change config, so either asks git
# again. Not on .git's own time: every file made in it moves that (git's
# index.lock on any status, the sync's own record every few seconds), so
# a tree in use was asked on every poll. A .git that is a file (a
# worktree) is asked every time. Nothing is kept longer than GIT_FACTS_S
# and a share of it more, the share a tree's own: a .git gone bad is
# noticed, and the trees do not all come due in one poll.
GIT_FACTS_S = 300.0
_git_facts_kept = {}


def _git_stamp(d):
    # HEAD by its contents, a few bytes that are the branch itself, since a
    # share that keeps times to the second would not tell two switches in
    # one second apart; config by its size and time.
    g = d / ".git"
    try:
        if not g.is_dir():
            return None
        c = (g / "config").stat()
        return ((g / "HEAD").read_bytes()[:512], c.st_size, c.st_mtime_ns)
    except OSError:
        return None


def _git_facts_for(d):
    """How long one tree's facts are kept: GIT_FACTS_S and up to half as
    much again, by its path."""
    return GIT_FACTS_S * (1 + (zlib.crc32(str(d).encode()) % 50) / 100)


def _git_facts(d):
    """(git_ok, linked, fhost, forge, github, branch) for one project."""
    stamp = _git_stamp(d)
    hit = _git_facts_kept.get(str(d))
    if stamp is not None and hit and hit[0] == stamp and time.time() - hit[1] < _git_facts_for(d):
        return hit[2]
    branch, git_ok, linked, github, fhost, forge = None, False, True, False, "", forges.OTHER
    if (d / ".git").exists():
        # Asking git rather than trusting the directory's existence: a
        # half-copied or corrupt .git looks identical from out here, and a
        # repo git cannot read is not one anything can act on.
        git_ok = gitview.is_repo(d)
    if git_ok:
        # Asked of git, not read out of .git/config: a worktree or a
        # submodule keeps its config elsewhere, and these drive visible
        # controls (the chain on the row; the GitHub command card's
        # ghosting), so a wrong guess here offers an action that cannot
        # work. -v for the URLs, which is what says which host it is on.
        remotes = gitview.read(d, "remote", "-v", timeout=10) or ""
        linked = bool(remotes.strip())
        # Which forge, for the chain's own words, and `github` still on its
        # own, because the command card runs `gh` and that is GitHub's and
        # nobody else's.
        fhost = _remote_host(remotes) if linked else ""
        forge = forges.forge_of(fhost)
        github = fhost.lower().split(":")[0] == "github.com"
        branch = (gitview.read(d, "symbolic-ref", "--short", "-q", "HEAD", timeout=10) or "").strip() or "(detached)"
    facts = (git_ok, linked, fhost, forge, github, branch)
    if stamp is not None:
        _git_facts_kept[str(d)] = (stamp, time.time(), facts)
    return facts


def _listed(d, cloning):
    """Whether the walk lists directory `d` as a project: the one rule for
    the whole list and for its names alone (project_names)."""
    # Only what AerieOS made: a folder made by
    # hand on the share is not a project, and Import is the way one comes in.
    if not registry.is_project(d.name):
        return False
    # Mid-clone: a directory with a .git and not much else, which every
    # check reads as a repository in a strange state. The job row is
    # already saying what it really is.
    if d.name == cloning:
        return False
    # Hidden directories are not projects: the whole projects folder is
    # mounted now, so this list would otherwise open with the share's own
    # furniture (.Recycle.Bin and friends) presented as things to fix.
    #
    # .bbignore is the general form of the same idea, and the one thing
    # here an operator can drive: a directory holding that file is not a
    # project and is not listed. The container drops it into any path of
    # its own that lands inside the projects share (the toolchain store, when
    # someone maps it inside the projects folder rather than beside it),
    # and anyone can create one by hand for a directory they would rather
    # not see. It hides; locking a project is the thing that *blocks*, and
    # that is a different control with a different guarantee.
    if not d.is_dir() or d.name.startswith(".") or (d / IGNORE_MARKER).exists():
        return False
    # An empty directory is the one thing never reported. It is not a
    # problem to fix but a mount point waiting for content, or a leftover,
    # and flagging it would be noise on every boot. One this user cannot
    # read, write or enter is listed, with what is wrong with it.
    if not all(os.access(d, m) for m in (os.R_OK, os.W_OK, os.X_OK)):
        return True
    try:
        return any(d.iterdir())
    except OSError:
        return True


def _place(listed):
    """Every listed repository in a project: one recorded since, by
    an import, a clone or a first run, gets one of its own, its owner,
    settings, reads, people and marks moving onto it as migration 0010 moves
    them; one put back from the trash by hand goes back into its own. Asked
    by the status read and by project_names, so an access check never meets
    a repository in no project."""
    for key, first in repos.place(listed):
        membership.adopt(key, first)
        prefs.adopt(key, first)
        prefs.regrant(key, [first])
        users.rekey(first, key)
        projects.rekey(first, key)


def project_names(who):
    """The names of the projects `who` may see, in the list's order: what
    project_list answers to "is this a project?" (the access check most
    handlers make), without describing each one, which costs the status
    read's half second (the Git view asked for the
    whole list five times as it opened)."""
    with timing.timed("project_names"):
        try:
            here = sorted(WORKSPACE.iterdir()) if WORKSPACE.is_dir() else []
        except OSError:
            return []
        cloning = projects.busy_name()
        registry.sync()
        rows = [{"name": d.name} for d in here if _listed(d, cloning)]
        _place({r["name"] for r in rows})
        # ...and each project with no repository, whose key is what
        # its sessions, its containers and its settings are reached by.
        rows += [{"name": k} for k in repos.empty_keys()]
        return [p["name"] for p in _projects_seen_by(who, rows)]


def _projects_on_disk():
    """The directories under /workspace that are projects, each with what is
    wrong with it: the walk, the permissions, and what git says of the
    repository. One dict of facts per project (`dir`, `name`, `issues`,
    `git`, `git_ok`, `linked`, `github`, `fhost`, `forge`), for
    _project_columns to dress into the row the page reads, plus the list
    to hand back as it stands when there is nothing to walk: no workspace,
    or one this user cannot list. Nothing here asks who is looking; that is
    _projects_seen_by, and the split is the point: this stays one
    description of the share.
    """
    out = []
    uid, gid = os.getuid(), os.getgid()
    try:
        if not WORKSPACE.is_dir():
            return out, out
    except OSError:
        pass                    # unreadable: reported by the listing below
    try:
        here = sorted(WORKSPACE.iterdir())
    except OSError:
        # A workspace this user cannot list is a mount to fix, not a reason for
        # the runner card and the terminal to stop working too.
        return out, [{"name": str(WORKSPACE), "git": None,
                      "last_claude": None,
                      "issues": [{"level": "error",
                                  "text": f"cannot list this directory as uid {uid}:{gid}"
                                          "; chown it to PUID:PGID on the host"}]}]
    cloning = projects.busy_name()
    # Only what AerieOS made: a folder made by
    # hand on the share is not a project, and Import is the way one comes in.
    with timing.timed("projects:registry"):
        registry.sync()
    for d in here:
        if not _listed(d, cloning):
            continue
        issues = []

        # Permissions first, and reported even when everything after fails.
        # A directory this user cannot read also fails the git check below, so
        # checking git first would file a permissions problem as "not a repo"
        # and hide it under the rule that never shows those.
        missing = [n for n, m in (("read", os.R_OK), ("write", os.W_OK), ("enter", os.X_OK))
                   if not os.access(d, m)]
        if missing:
            issues.append({"level": "error",
                           "text": f"cannot {', '.join(missing)} this directory as "
                                   f"uid {uid}:{gid}; chown it to PUID:PGID on the host"})

        # Path.is_file() only swallows ENOENT/ENOTDIR/EBADF/ELOOP; EACCES is
        # re-raised, so an unreadable project directory took out the whole
        # status endpoint rather than being reported as the one thing wrong.

        # linked defaults to True and github to False: each gates an offered
        # action (the chain on the row; the GitHub command buttons), and a
        # project this loop could not examine must get no offer rather than a
        # broken one, which is the opposite default for the two. The forge
        # defaults with them, and to the entry that promises nothing.
        branch, git_ok, linked, github = None, False, True, False
        fhost, forge = "", forges.OTHER
        if not missing:
            with timing.timed("projects:git"):
                git_ok, linked, fhost, forge, github, branch = _git_facts(d)
            if not git_ok:
                issues.append({"level": "error", "text": "no valid git repository"})

        out.append({"dir": d, "name": d.name, "issues": issues, "git": branch,
                    "git_ok": git_ok, "linked": linked, "github": github,
                    "fhost": fhost, "forge": forge})
    # Two projects whose names slug alike are one dev instance: `My.App` and
    # `my-app` both slug to my-app, which is one compose project name, one env
    # file and one data directory driven by two rows that know nothing about
    # each other. Nothing owns the moment a directory appears under /workspace,
    # so it cannot be refused the way a container's name is, but this is the
    # only place that sees every name at once, which makes it the only place
    # that can say so at all.
    #
    # A warning, not an error: both projects are real and everything except the
    # dev instance works. An error would take them out of findings attribution
    # and off the Claude button, which would be a bigger fault than the one
    # being reported.
    by_slug = {}
    for row in out:
        by_slug.setdefault(devapp._slug(row["name"]), []).append(row)
    for slug, rows in by_slug.items():
        if len(rows) < 2:
            continue
        for row in rows:
            others = ", ".join(r["name"] for r in rows if r is not row)
            row["issues"].append({
                "level": "warning",
                "text": f"this name and {others} both shorten to “{slug}”: a "
                        f"dev instance of either is the same containers, env "
                        f"file and data directory. Rename one before using it"})
    return out, None


def lock_may(name, uid, admin, rec):
    """Whether this account may press the project's Lock or Unlock:
    its owner or an administrator to lock; to unlock, an administrator's
    lock is an administrator's to lift and an owner's lock the owner's."""
    if not uid:
        return False
    mine = membership.owner_of(name) == uid
    if not rec:
        return mine or admin
    return admin if rec.get("admin") else mine


def _project_cards(who, ps):
    """{key: card} for every project this account sees: its name and
    id, its repositories in their order (those it sees), and its marks as
    the account has them (pinned, group, color, archived: a person's own;
    locked: the project's), with what the account may do about each."""
    me_uid = "" if (who or {}).get("session") else users.uid_of(who)
    me_admin = bool(me_uid) and users.is_admin(who)
    locked = projects.load_locks()
    archived = set(projects.load_archived(users.uid_of(who)))
    pins = projects.load_project_pins(users.uid_of(who))
    groups = projects.load_project_groups(users.uid_of(who))
    colors = projects.load_marks("color", users.uid_of(who))
    seen = {p["name"] for p in ps}
    out = {}
    for k, ms in repos.all_members().items():
        if not users.may_see(who, k):
            continue
        owner = membership.owner_of(k)
        out[k] = {"name": registry.label(k), "pid": registry.pid(k),
                  "members": [m for m in ms if m in seen],
                  "may": bool(me_uid) and (me_admin or membership.may_manage(who, k)),
                  "locked": k in locked, "locked_admin": bool(locked.get(k, {}).get("admin")),
                  "locked_me": k in locked and bool(projects.locked_out(k, me_uid)),
                  "may_lock": lock_may(k, me_uid, me_admin, locked.get(k)),
                  "archived": k in archived,
                  "may_archive": bool(me_uid),
                  "owner_name": membership.owner_name(k) or "",
                  "owner_mine": bool(me_uid) and owner == me_uid,
                  "pinned": k in pins,
                  "group": groups.get(k, ""), "color": colors.get(k, "")}
    return out


def _tpart(name, fn, *a):
    """fn(*a), its time added to the request's part `name` (timing.py)."""
    with timing.timed(name):
        return fn(*a)


def _project_columns(who, facts):
    """The row the page reads for each project _projects_on_disk found: its
    facts, and everything else a row carries. The project's own settings
    and this account's own on it, where its sessions run and why nothing
    runs there right now, the notebook's counts, the newest transcript.
    Every file that serves the whole list is read once here rather than per
    row: this runs on the fifteen-second poll.
    """
    _t0 = time.monotonic()
    locked = projects.load_locks()
    # This account's own archive: a person's view, as their favorites are.
    archived = set(projects.load_archived(users.uid_of(who)))
    # Who may archive: anybody signed in, for themselves, never a session.
    # Who may lock: the project's owner or an administrator; an owner's lock
    # is lifted by the owner, an administrator's by an administrator.
    me_uid = "" if (who or {}).get("session") else users.uid_of(who)
    me_admin = bool(me_uid) and users.is_admin(who)
    # Each directory's id and the name it is shown under: synced with
    # the disk here, two listdirs and no write when nothing moved.
    reg = registry.sync()["projects"]
    # ...and every repository in a project.
    _place({f["name"] for f in facts if f.get("name")})
    pins = projects.load_project_pins(users.uid_of(who))
    groups = projects.load_project_groups(users.uid_of(who))
    # One small file for the whole list, read here rather than per row: this
    # runs on the fifteen-second poll and a per-project read would be a dozen
    # opens for a dozen values that came from the same dictionary.
    # With the workspace, so each row also says what `aerie test` would run
    # there with nothing set; the settings field offers it as what an
    # empty box means.
    project_prefs = prefs.all_projects(WORKSPACE)
    # The color this account gives each project (a
    # person's own, not the project's), starting from what the projects
    # wore before that, for an account that has not picked one yet.
    colors = projects.load_marks("color", users.uid_of(who))
    # ...and, in one read each, what the ACCOUNT ASKING chose per project and
    # the author its commits carry with nothing overridden. The model, the
    # effort and the commit identity are the person's, not the directory's
    # (prefs.for_user), so they are resolved against `who` here rather than
    # read off the project.
    mine_prefs = prefs.all_for_user(users.uid_of(who))
    base_git = users.git_identity(who)
    # One answer per node about its agent, for every project row on it.
    node_gaps = {}
    # ...and its name, for the row to wear beside the project's.
    node_names = {}
    # ...and which of them were un-enrolled: a project left on one keeps it,
    # named, so the person can see where it used to run.
    removed_nodes = set()
    if not NODES_DOWN:
        _t1 = time.monotonic()
        for n in nodes.node_list(all=True):
            node_names[n["id"]] = n["name"]
            if n["state"] == "retired":
                removed_nodes.add(n["id"])
                continue
            if n["kind"] == "agent" and n.get("live"):
                why = nodes.agent_stale(n)
                if why:
                    node_gaps[n["id"]] = why
        timing.add("projects:setup:nodes", (time.monotonic() - _t1) * 1000)
    # ...and the phone each node has, from one read: a row's Phone
    # button.
    with timing.timed("projects:setup:phones"):
        phones = phone.by_node(users.uid_of(who))
    # ...and the sharper answer for the Claude button: a node from another
    # WINDOW holds this project's sessions; one merely behind does not.
    with timing.timed("projects:setup:holds"):
        held_nodes = node_holds()
        # ...and the nodes that hold no coding agent, whose Start agent is
        # an Install that opens the Library on that node.
        no_agent = {} if NODES_DOWN else {i: i for i in nodeagents.missing_nodes()}
    _t1 = time.monotonic()
    open_roadmap = roadmap.counts()
    # One batch spans the notebook, so the count the panel shows has to be
    # both halves added up; a banner reporting only the roadmap's would read
    # as "nothing much" while a dozen tracker changes sat unrecorded.
    # Each from what its store's file is now (_derived): a status
    # read parsed roadmap.json and bugs.json twice each, under their locks.
    # The batches are copied, as the merge below adds into them.
    roadmap_batches = {k: dict(v) for k, v in _derived(STATE / "roadmap.json", "batches", roadmap.batches).items()}
    for name, b in _derived(STATE / "bugs.json", "batches", bugs.batches).items():
        if name in roadmap_batches:
            roadmap_batches[name]["changes"] += b.get("changes", 0)
            roadmap_batches[name]["at"] = min(roadmap_batches[name]["at"], b["at"])
        else:
            roadmap_batches[name] = b
    # Counts only. The notebook's six revisions used to ride here, which put
    # half of one tab on this fifteen-second poll while the other half rode
    # /api/revs at a second and a half; they are all on /api/revs now (see
    # revisions()), and this poll stopped paying to compute them.
    bug_counts = _derived(STATE / "bugs.json", "counts", bugs.counts)      # open bugs per project, for the row and the app
    test_counts = _derived(STATE / "tests.json", "counts", testreg.counts)
    rule_counts = _derived(STATE / "rules.json", "counts", rules.counts)
    # What a session has waiting for the operator (roadmap #27): the count
    # lights the bell and the notebook band.
    pend_counts = _derived(STATE / "pending.json", "counts", pending.counts)
    timing.add("projects:setup:notebook", (time.monotonic() - _t1) * 1000)
    # The setup above, every file the whole list reads once, as one part.
    timing.add("projects:setup", (time.monotonic() - _t0) * 1000)
    out = []
    for f in facts:
        d, issues = f["dir"], f["issues"]
        branch, git_ok, linked, github = f["git"], f["git_ok"], f["linked"], f["github"]
        fhost, forge = f["fhost"], f["forge"]
        # Every directory is still reported. The dashboard decides what to show,
        # and SARIF paths are attributed by matching these names, so dropping
        # one here would silently orphan its findings.
        # Locking is reported by the boolean below and nothing else. It used to
        # add an issue too, which the row printed under the name: a whole
        # sentence restating what the padlock beside the name already says, on
        # every locked row, forever. It is also not a fault, and the issue list
        # is where faults go.
        with timing.timed("projects:session_at"):
            sa = _session_at(d.name)
        with timing.timed("projects:session_nodes"):
            sa["session_nodes"] = _session_nodes(d.name)
        with timing.timed("projects:memory"):
            mem_census = memory.census(d.name, home=home_for(users.uid_of(who)))
        # Its project's: the marks and the people are kept by project.
        pk = d.name if f.get("work") else repos.key_of(d.name)
        out.append({"name": d.name, "project": pk, "git": branch, "git_ok": git_ok,
                    # A project with no repository: the row its card's
                    # Start agent and its settings read, listed as no
                    # repository, with no notebook to open.
                    "work": bool(f.get("work")),
                    # The name people see and the project's id; `name`
                    # stays the directory, which every store keys by.
                    "label": str((reg.get(d.name) or {}).get("name") or d.name),
                    "pid": int((reg.get(d.name) or {}).get("id") or 0),
                    "linked": linked, "github": github,
                    # Which host it is linked to, for the chain to say so in
                    # its own words. "" when there is no remote to be on, and
                    # the ADDRESS rather than the catalog's generic label when
                    # nobody has said what that server runs: "Unlink from
                    # Another git host" names nothing a person could check.
                    "forge": forge["id"] if linked else "",
                    "forge_name": ("" if not linked
                                   else forge["name"] if forge["id"] != forges.OTHER["id"]
                                   else fhost or forge["name"]),
                    "forge_host": fhost,
                    "locked": pk in locked,
                    # ...an administrator's lock, which holds its owner too.
                    "locked_admin": bool(locked.get(pk, {}).get("admin")),
                    # ...and whether it holds this account out, as the server
                    # refuses: what the page shuts on.
                    "locked_me": pk in locked and bool(projects.locked_out(d.name, me_uid or users.uid_of(who))),
                    "archived": pk in archived,
                    "owner_name": membership.owner_name(d.name) or "",
                    "owner_mine": bool(me_uid) and membership.owner_of(d.name) == me_uid,
                    "may_lock": lock_may(d.name, me_uid, me_admin, locked.get(pk)),
                    "may_archive": bool(me_uid),
                    "pinned": pk in pins,
                    # The group this account files it under, or "".
                    "group": groups.get(pk, ""),
                    # ...and the color it gives it, or "".
                    "color": colors.get(pk, ""),
                    # Whether it carries its own access token, so the rename
                    # dialog can offer to change one without offering to
                    # invent one for a local repo that never had any.
                    "has_token": (STATE / "gitcreds" / d.name).is_file(),
                    # A brief waiting for the first session: Start agent
                    # opens its dialog rather than a session.
                    "brief": brief.pending(d.name),
                    "push": projects.may_push(d.name),
                    # The project's own settings: its node, what build and
                    # test run, the gates. NOT the model, the effort or the
                    # commit author, which are whoever is asking's.
                    # ...read on its own where the whole-list read has no
                    # record for it or its project (a dial set
                    # in a notebook leaves the project with none).
                    "prefs": project_prefs.get(d.name) or prefs.get(d.name),
                    # Who may move its version (version.py's policy), for the
                    # settings panel's Move the version dial.
                    "version_policy": version.policy(d.name),
                    # ...and this account's own, on this project. On the row
                    # because the settings dialog draws from the poll like
                    # every other field it shows, and per account because two
                    # people on one project are two authors on two models.
                    # `yours`, because `mine` on this row is already taken by
                    # may_work: whether the project is this account's to change.
                    "yours": mine_prefs.get(d.name, {"model": "", "effort": "", "reply": "", "asks": "",
                                                     "git_name": "", "git_email": ""}),
                    # Any model through a router: the models the
                    # router allows this project, with their context and
                    # price, and what the project has spent through it.
                    "router": _tpart("projects:router", _router_row, d.name),
                    # ...and which nodes' routers allow it, so
                    # its settings say what it may reach: [{node, name}].
                    "router_on": _tpart("projects:router_on", _router_on, d.name),
                    # Whether a commit here would carry an author, asked WITH
                    # the override: somebody whose Profile has no email can
                    # still set one for this project, and then a session may
                    # start and push here even though the global flag is off.
                    # ...and always on a project with no repository:
                    # nothing is committed there.
                    "git_ready": True if f.get("work") else _row_git_ready(base_git, mine_prefs.get(d.name))
                                 if users.uid_of(who) else True,
                    "push_how": _tpart("projects:push_how", projects.push_how, d.name),
                    # Whether its settings are this account's to change:
                    # the page locks them, with the reason, where not.
                    "may_settings": not _tpart("projects:may", users.may, who, "settings", d.name) if who else True,
                    # ...and the reason where not, which the Snapshots and
                    # Running sessions sections say without asking for what
                    # they would only be refused.
                    "settings_why": _tpart("projects:may", users.may, who, "settings", d.name) if who else "",
                    # ...and whether its git host access is this account's to
                    # read and give its own token to: the Repository
                    # section asks for none of it where not, rather than being
                    # refused for every open.
                    "may_gitauth": not _tpart("projects:may", users.may, who, "git-auth", d.name) if who else True,
                    # ...and whether its Deploy section is this account's to
                    # read: not asked for where a role does not give it.
                    "may_deploy": not _tpart("projects:may", users.may, who, "deploy-read", d.name) if who else True,
                    # ...and why its notebook, its tree and the project itself
                    # are not this account's to change, or "": a role
                    # that gives Projects Read alone sees the page with every
                    # writing control dead and this said under it, rather
                    # than each refused only at the press.
                    "write_why": _tpart("projects:may", users.may, who, "write", d.name) if who else "",
                    "trash_why": _tpart("projects:may", users.may, who, "trash", d.name) if who else "",
                    # ...and why its version is not this account's to move or
                    # release (Releases and versions Write), for the
                    # Artifacts view's bumps, Release and Set.
                    "release_why": _tpart("projects:may", users.may, who, "version", d.name) if who else "",
                    # Whether this project has a compose file, which is the
                    # same question as "could its tests run in a container of
                    # its own": the settings dialog offers that choice only
                    # where there is something to run in.
                    "has_compose": _tpart("projects:compose", devapp.project_has_compose, d.name),
                    # The newest transcript, read through the home's link
                    # onto the projects share (lib/common.sh's
                    # claude_projects_link), so a conversation a node's
                    # session had is offered here and continued there.
                    "last_claude": _tpart("projects:last_claude", last_claude, d, users.uid_of(who)),
                    # ...and each other coding agent's newest, for its own
                    # Resume in the chooser (a ChatGPT
                    # conversation was there and nothing offered it back).
                    "last_agents": _tpart("projects:last_agents", last_every, d, users.uid_of(who)),
                    # Where this project's sessions run (roadmap #24): the
                    # node's name, or "" for here, and why the button is
                    # dead when its node cannot take one. The proxy decides
                    # the same way, so the row and the refusal agree.
                    **sa,
                    # What Claude remembers here. On the row because a memory
                    # nobody knows about is the one that goes wrong quietly.
                    "memories": mem_census["count"],
                    # ...and what is still to do, which is the number on the row
                    # actually worth glancing at.
                    "roadmap": open_roadmap.get(d.name, 0),
                    # So the open notebook learns a session has started one
                    # without waiting for the operator to touch something.
                    "todo_batch": roadmap_batches.get(d.name),
                    "bugs": bug_counts.get(d.name, 0),
                    "tests": test_counts.get(d.name, 0),
                    # The test run going right now, if `aerie test` said so:
                    # {since, cmd, by}, or null. The companion app times
                    # its turn note by it and the project's During-a-test-run
                    # setting.
                    "testing": _tpart("projects:testing", testreg.running, d.name),
                    "rules": rule_counts.get(d.name, 0),
                    "pending": pend_counts.get(d.name, 0),
                    # Why nothing routed to this project's node runs right
                    # now (its agent behind, or from another window), so
                    # the Artifacts tab and the bell say so before a job is
                    # refused. "" is the ordinary state.
                    "node_gap": node_gaps.get(project_prefs.get(d.name, {}).get("node") or "", ""),
                    # Which node this project's work runs on, by name, or ""
                    # for none: the row says "(node: X)" beside the name.
                    "node_name": node_names.get(project_prefs.get(d.name, {}).get("node") or "", ""),
                    # The project's node was un-enrolled: the settings picker
                    # keeps it, marked, and the row says why Claude is off.
                    "node_removed": (project_prefs.get(d.name, {}).get("node") or "") in removed_nodes,
                    # The phone on its node: whose, and whether it is this
                    # account's.
                    "phone": phones.get(project_prefs.get(d.name, {}).get("node") or ""),
                    # Why no Claude session may run here right now, or "":
                    # its own node's agent is from another compatibility
                    # window. The button ghosts on this and bb-tty refuses on
                    # the same fact; the sweep ends what is running. Per
                    # project: another project's node being out of window is
                    # not this row's hold.
                    # The project's node, when it holds no coding agent, or "".
                    "no_agent": no_agent.get(project_prefs.get(d.name, {}).get("node") or "", ""),
                    "held": held_nodes.get(
                        project_prefs.get(d.name, {}).get("node") or "", "")
                    # ...or its map is still building (mapping.py): the
                    # same ghosting, for the seconds it takes.
                    or _tpart("projects:mapping", mapping.held, d.name),
                    "issues": issues})
    return out


def _projects_seen_by(who, rows):
    """Which of the rows the account asking may see at all, and which of
    those are its to work on (`mine`, users.may_work). The one decision
    about who sees what, made last, over rows that were described without
    regard to it.
    """
    # The last thing, so everything above it stays one description of the
    # share and this stays one decision about who sees it.
    #
    # Two decisions now, and they are different questions. A `user` is shown
    # only what it was given, because a project it cannot work on is one it
    # has no reason to know exists. An ADMINISTRATOR is shown everything and
    # told which of them are theirs to change: hiding a project from somebody
    # who administers the box would only send them looking for it, and the
    # list they keep is a seatbelt against editing the wrong one rather than a
    # wall (users.may_work).
    # By project: an account's list names projects, and a repository
    # is seen when its project is on it.
    if not users.sees_all(who):
        rows = [p for p in rows if users.may_see(who, p["name"])]
    for p in rows:
        p["mine"] = users.may_work(who, p["name"])
    return rows


def project_list(who):
    """_project_list, timed (timing.py): nearly every read asks for it."""
    with timing.timed("project_list"), nodes.held():
        return _project_list(who)


def _project_list(who):
    """Every directory under /workspace that is a project, with what is wrong
    with it. Named _list because `projects` is the module beside this one that
    creates them: one name for the reading and one for the writing.

    `who` is the account asking (Handler._who()), and it is REQUIRED rather
    than defaulted for the reason the whole scheme leans on: this is the one
    function that decides which projects exist, and a call site that forgot to
    say who was asking would quietly show every project to everybody. Missing
    it is a TypeError, which a test finds; defaulting it would be a hole
    nothing finds. The server's own non-request contexts pass users.ALL and
    say so.

    Filtering here is also most of the authorization. Fifteen handlers ask
    "is this a project?" against this list, so a project somebody cannot see
    is not refused to them: it does not exist, which is the same answer a
    typo gets and leaks nothing by comparison.
    """
    facts, fault = _projects_on_disk()
    if fault is not None:
        return fault
    return _projects_seen_by(who, _project_columns(who, facts + _work_facts()))


def _work_facts():
    """A fact per project with no repository, shaped as
    _projects_on_disk shapes a repository's: its folder (made when it is
    missing, so a session and a node's copy find it), no git and nothing
    wrong with it. `work` marks it for the row."""
    out = []
    for k in repos.empty_keys():
        d = repos.work_folder(k)
        out.append({"dir": d if d is not None else WORKSPACE / k, "name": k, "issues": [], "git": None,
                    "git_ok": False, "linked": False, "github": False, "fhost": "", "forge": forges.OTHER,
                    "work": True})
    return out


def session_cwds():
    """Session name -> {cwd, title} of its active pane.

    cwd is where a terminal *is* right now, which is not where it was opened:
    the tab is labeled from this, so a `cd` shows up in the strip. The pane
    title rides along because for an agent whose row says so it is a status
    report; see title_state below.
    """
    # Title last and split bounded, so a title containing a tab cannot shift
    # the fields before it.
    r = run(["tmux", "list-panes", "-a", "-F",
             "#{session_name}\t#{pane_active}\t#{pane_current_path}\t#{pane_title}"],
            timeout=10)
    out = {}
    if r["code"] != 0:
        return out
    for line in r["out"].splitlines():
        parts = line.split("\t", 3)
        if len(parts) == 4 and parts[1] == "1":
            out[parts[0]] = {"cwd": parts[2], "title": parts[3]}
    return out


# An agent whose row says state_from title reports its state through the
# terminal title, and tmux keeps that per pane: its manifest says the marks
# (agent.title). Claude Code's, observed against a live session: a working
# session's title starts with a frame of its working mark and the task
# summary ("◐ Fix the login flow"); one waiting for input starts with its
# waiting mark ("✳ Claude Code" fresh, "✳ Fix the login flow" after a turn).
# Before the REPL (trust dialog, theme picker) no title is set at all, which
# reads as "waiting": those screens are waiting for input.
#
# Activity timestamps are deliberately NOT the signal here: the TUI goes
# quiet while a long tool call runs, so "no output lately" cannot tell a
# session hard at work from one sitting at the prompt.


def gpu_for(project, node_id=""):
    """Whether a session on `project` may compute on its node's NVIDIA card:
    "on"; "node" when the node's switch is off; "project" when the
    project's own setting is. The project's says no first, being the
    narrower of the two. The node is the one the session was started on,
    else the project's own."""
    p = prefs.get(project) or {}
    if p.get("gpu") == "off":
        return "project"
    if not NODES_DOWN:
        nid = node_id or p.get("node") or ""
        n = nodes.node(nid) if nid else None
        if n and (n.get("config") or {}).get("no_gpu_compute"):
            return "node"
    return "on"


# What a Resume says to a session an outage held: the gate told it to
# write where it was and stop, so this is where it picks up.
RESUME_LINE = ("AerieOS is back after an update. Pick up where you stopped: read the note you "
               "left on where you were and what was next, and carry on.")


def _resume_held(who, nid, session, project="", agent="", slot=1):
    """The bell's Resume on a session an outage stopped: the line typed
    into that agent's session in that slot (notify.tell, which presses Enter
    only if it echoed), for its own account or an administrator, and the row
    put away. A press that names no project, agent or slot (a page from
    before they were sent) is the first such row of that account there."""
    if NODES_DOWN:
        return {"error": "the node store did not open"}, 500
    uid = users.uid_of(who)
    slot = int(slot) if str(slot or "").isdigit() else 1
    row = next((r for r in _held_rows(who) if r["node_id"] == nid and r["session"] == session
                and (not project or r["project"] == project) and (not (agent or project) or (r["agent"] == agent and r["slot"] == slot))), None)
    if not row:
        return {"error": "no session held there that is yours to resume"}, 404
    said = notify.tell(row["target"], RESUME_LINE, sessions_anywhere(), who=who)
    if said.get("error"):
        return said, 409
    # Put away only once it went: a line typed into a session busy in
    # a turn or its Stop hook sits unsent in the box, and the row put away
    # with it left nothing saying the session was still waiting.
    if said.get("sent"):
        bellseen.dismiss(uid, [row["key"]])
    return {"ok": True, **said}, 200


def _att_words(a):
    """One row of the bell as a title and a line (bellwords.row), a space by
    the name a person reads."""
    return bellwords.row(a, registry.label)


def _ask_words(a):
    """An ask in one line, the page's (page-bell.js askTag)."""
    return bellwords.ask(a, registry.label) + ": needs your answer"


def _bell_rows_for(who):
    """The bell as the page draws it, composed here for the rows sent
    elsewhere (reach.tick): [{key, kind, title, text, url}], each keyed so
    a repeat is held while unchanged. Kinds: asks, needs, ci, invites,
    sync."""
    if not who:
        return []
    uid = users.uid_of(who)
    out = []
    try:
        for a in phone.requests_open(uid, users.is_admin(who)):
            out.append({"key": f"ask:{a.get('id')}", "kind": "asks", "title": _ask_words(a),
                        "text": " ".join(a.get("cmd") or [])[:200] if a.get("kind") != "rebuild" else "", "url": ""})
    except Exception as e:                                      # noqa: BLE001 (one source failing is not the bell's end)
        print(f"[dashboard] reach: the asks could not be read: {type(e).__name__}: {e}", flush=True)
    att, _hidden = _attention(who)
    for a in att:
        key = a.get("key") or f"{a.get('kind')}:{a.get('id') or a.get('node') or a.get('project') or ''}@{a.get('to') or a.get('at') or ''}"
        t, text = _att_words(a)
        out.append({"key": "need:" + key, "kind": "needs", "title": t, "text": text, "url": ""})
    tf = _two_factor_due(who)
    if tf:
        t, text = _att_words(tf)
        out.append({"key": "need:" + (tf.get("key") or f"2fa:{uid}"), "kind": "needs", "title": t, "text": text, "url": ""})
    for c in bellseen.filter_rows(uid, ciwatch.red(project_names(who)))[0]:
        out.append({"key": c["key"], "kind": "ci", "title": f"CI failing in {registry.label(c['project'])}", "text": c.get("text", ""), "url": c.get("url", "")})
    for i in membership.mine(who):
        out.append({"key": f"invite:{i['id']}", "kind": "invites", "title": f"{i.get('by') or 'Somebody'} invited you to {registry.label(i['project'])}", "text": "", "url": ""})
    for c in wssync.conflicts(lambda p: users.may_see(who, p)):
        out.append({"key": f"sync:{c.get('project')}:{c.get('kept_as')}", "kind": "sync",
                    "title": f"Changed in two places: {registry.label(c.get('project', ''))}", "text": f"{c.get('path', '')}, kept as {c.get('kept_as', '')}", "url": ""})
    return out


def _whole_bell(who):
    """This account's rows as the history reads them: the nodes' and the
    spaces', a red CI run and a file changed in two places, with what it has
    put away still among them (a row put away has not ended); None while the
    nodes cannot be read, when every trouble would look over."""
    if NODES_DOWN or not who:
        return None
    rows = _attention_rows(who) + ciwatch.red(project_names(who)) + [
        {**c, "kind": "sync", "key": f"sync:{c.get('project')}:{c.get('kept_as')}"} for c in wssync.conflicts(lambda p: users.may_see(who, p))]
    return bellseen.filter_rows("", rows)[0]


def _troubles_past():
    """What broke, and what is over, onto each account's history
    (troubles.tick)."""
    by_uid = {u["uid"]: u for u in users.all_users() if u.get("uid")}
    troubles.tick(lambda uid: _whole_bell(by_uid.get(uid)), list(by_uid), registry.label)


def _asks_past():
    """Every ask that ended, or whose command did, onto the history of the
    accounts it concerned (troubles.asks)."""
    people = [(u["uid"], users.is_admin(u)) for u in users.all_users() if u.get("uid")]
    troubles.asks(phone.untold(people), registry.label)


def _jobs_past(uid=""):
    """The jobs followed from a page that ended (troubles.jobs), one
    account's or everybody's."""
    if not NODES_DOWN:
        troubles.jobs(lambda jid: nodes.job(jid, with_log=False), only=uid)


def _page_url():
    """Where the page is reached, for a link in a message: the hostname
    the Connection or the tunnel names, else nothing."""
    host = settings.get("tls_host") or settings.get("tunnel_host") or ""
    return f"https://{host}/" if host else ""


def _own_node_id():
    """The controller's own machine's node, or "": where a bare-metal
    install's update runs."""
    return next((n["id"] for n in nodes.node_list() if nodes.own_machine(n) and n.get("state") != "retired"), "")


def _reach_loop():
    """The minute loop: each person's bell to the destinations they
    keep, what is new, outside their quiet window; and what happened since
    the last pass onto each account's history (troubles.py)."""
    while True:
        time.sleep(60)
        try:
            by_uid = {u.get("uid"): u for u in users.all_users() if u.get("uid")}
            people = set(by_uid)
            reach.tick(lambda uid, m=by_uid: _bell_rows_for(m.get(uid)), people, _page_url(),
                       zone_of=lambda uid, m=by_uid: users.prefs(m.get(uid)).get("tz", ""))
        except Exception as e:                                  # noqa: BLE001 (the loop outlives one bad pass)
            print(f"[dashboard] reach: {type(e).__name__}: {e}", flush=True)
        # ...and each account's history, one part failing never the others'.
        for part in (_troubles_past, _asks_past, _jobs_past):
            try:
                part()
            except Exception as e:                              # noqa: BLE001
                print(f"[dashboard] history: {type(e).__name__}: {e}", flush=True)


def _two_factor_due(who, every=False):
    """The bell's standing notice, or None: an account with no
    second factor is told to add one, put away for a day at most (its key
    holds the day), gone the moment it has one. `every` says it though it is
    put away."""
    uid = users.uid_of(who)
    if not uid or (who or {}).get("session") or mfa.enabled(uid):
        return None
    required = roles.two_factor_required(users.get(who["name"]) or {})
    key = f"2fa:{uid}@{time.strftime('%Y-%m-%d')}"
    if not required and not every and key in bellseen.dismissed(uid):
        return None
    return {"kind": "two-factor", "key": "" if required else key, "required": required}


def _token_rows():
    """nodes.token_attention, a token's read named with its account's name;
    a reused token and a node turned away name no account (one of
    those took the bell's whole list down with a KeyError)."""
    rows = nodes.token_attention()
    if any(r.get("account") for r in rows):
        names = {u["uid"]: u["name"] for u in users.all_users()}
        for r in rows:
            if r.get("account"):
                r["who"] = names.get(r["account"], "")
    return rows


def _held_rows(who):
    """nodes.held_attention for this account, each row with the account's
    name, the session Resume is typed into and how a person reads it: the
    gate's mark names the ACCOUNT (bb-tty writes `bb-gate PROJECT ACCOUNT`)
    and, beside it, the agent and the slot that were held, whose session on
    that project it is. A mark from a gate from before it named them is
    the first agent's first slot, which is all such a gate ran for."""
    names = {u["uid"]: u["name"] for u in users.all_users()}
    rows = nodes.held_attention(users.uid_of(who), users.may(who, "admin") == "")
    for r in rows:
        r["who"] = names.get(r["uid"], "")
        a = agents.get(r.get("agent") or "") or (None if r.get("agent") else agents.default())
        r["target"] = users.tmux_prefix({"uid": r["uid"]}) + agents.session_name(r.get("agent") or "", r["project"], r.get("slot") or 1)
        # As a person reads it: the agent by its name, a slot past the first by its number.
        name, slot = (a.name if a else str(r.get("agent") or "")), int(r.get("slot") or 1)
        r["said"] = name + (f" {slot}" if slot > 1 else "")
    return rows


# A node is short of room under this much free on its root filesystem,
# Docker's or a store, or with this much of its memory used over ten
# minutes: the bell says so before the machine stops. Controller
# settings, Room.
def room_floor_gb():
    return settings.get("room_floor_gb")


def agent_updates():
    """How node agents take this controller's update: auto or press."""
    return settings.get("agent_updates")


def agent_first():
    """(whether an update sent unasked goes to one node first, the node picked or "")."""
    return bool(settings.get("agent_first")), str(settings.get("agent_first_node") or "")


def room_mem_pct():
    return settings.get("room_mem_pct")


CACHE_KEEP_DAYS = 14      # a project's build cache no job has used this long goes when its store is short
PHONE_SNAPSHOT_DAYS = 7   # a phone not started this long gives back its quick-boot snapshot when its disk is full


def schedule_queue(s, argv, by):
    """One run of a schedule as a job on its node: an exec job as the
    node's jobs account, or a system job as root on a node provisioned as a
    sandbox, as `aerie root run` is (nodes.root_wait's gate), never waited
    for. {job} or {error}."""
    # A space's own is one of its named actions through that action's own
    # call (spaceschedules.run), and nothing of it is ever run as a command.
    if s.get("space") or s.get("project"):
        return spaceschedules.run(s)
    nid = s.get("node") or ""
    n = nodes.node(nid) if nid else None
    if not n:
        return {"error": "its node is not enrolled any more: pick another"}
    t = int(s.get("timeout") or schedules.TIMEOUT_DEFAULT)
    principal = "schedule:" + str(s.get("id") or "")
    if s.get("system"):
        # One of the root agent's table, on the controller's
        # own machine alone, as the page that made it may queue it by hand.
        if not nodes.own_machine(n):
            return {"error": f"{n['name']} is not the controller's own machine, where the table's jobs run"}
        r = nodes.job_add(principal, {"node": nid}, "system",
                          {"apply": s["system"]["apply"], "config": schedules.system_config(s["system"]),
                           "timeout": schedules.system_timeout(s["system"])})
    elif s.get("as") == "root":
        if not (n.get("reported") or {}).get("sandbox"):
            return {"error": f"{n['name']} was not provisioned as an AerieOS sandbox, so root there is its owner's: "
                             "run it as the jobs account, or on a sandbox node"}
        if nodes.root_off(n):
            return {"error": nodes.root_off(n) + ": run it as the jobs account, or on another node"}
        spec = {"apply": "root", "timeout": t,
                "config": {"argv": argv, "why": f"the schedule {s.get('name', '')}", "by": by, "timeout": t}}
        r = nodes.job_add(principal, {"node": nid}, "system", spec)
    else:
        r = nodes.job_add(principal, {"node": nid}, "exec",
                          {"argv": argv, "timeout": t, "title": f"schedule: {s.get('name', '')}"[:120]})
    if r.get("job"):
        db.audit(by, "schedule-run", nid, {"schedule": s.get("id"), "job": r["job"], "as": s.get("as")})
    return r


def schedule_not_theirs(me, s):
    """Why `me` may not save, run or remove the schedule `s` as it stands or
    would stand, or "": an administrator may, and a space's own is for
    whoever may change its containers, as the space's own page asks
    (_space_schedule_why): Schedules Write ran a rebuild or a deploy of any
    space from here, one the person could not see among them.

    Schedules Write was asked and nothing else, so through a role of their
    own a person scheduled, and ran at once, a script as root on a sandbox
    node, where every other root is an administrator's to allow, and as a
    job on any node whatever Jobs their roles held. Nobody runs through a
    schedule what they may not run as a job: never as root or as one of the
    system's own, and on a node only with Jobs Write there."""
    if users.is_admin(me):
        return ""
    if s.get("space") or s.get("project"):
        return users.may(me, "docker-write", str(s.get("project") or ""))
    if s.get("system") or s.get("as") == "root":
        return ("a schedule that runs as root, or one of the system's own jobs, is an administrator's to save, run or remove: "
                "yours run as the node's jobs account")
    nid = str(s.get("node") or "")
    if nid and users.may_node(me, "jobs", nid):
        name = (nodes.node(nid) or {}).get("name") or nid
        return f"a schedule runs as a job on its node, and your roles do not give Jobs Write on {name}"
    return ""


def _job_state(jid):
    return ((nodes.job(jid, with_log=False) or {}).get("state") or "") if jid else ""


def _schedule_deploy(name, env, ref, principal, uid, said):
    """A deploy a space's schedule starts (spaceschedules.run), as its own
    job; its registry's token is the account's whose session set it."""
    r = deploys.start(name, env, ref, principal, uid, said)
    if r.get("ok"):
        db.audit(principal, "deploy-deploy", repos.key_of(name), {"repo": name, "env": env, "ref": ref,
                                                                 "commit": r.get("commit"), "job": r.get("job"), "by": said})
    return r


def _schedules_loop():
    """The schedules' timer: every half minute, what is due fires
    (schedules.tick: one run at a time, a missed one run once and said)."""
    while True:
        time.sleep(30)
        try:
            scanners.tick()
            schedules.tick(schedule_queue, _job_state)
        except Exception as e:  # noqa: BLE001 (a bad schedule never stops the timer)
            print(f"dashboard: schedules: {type(e).__name__}: {e}", flush=True)


def _ci_log_text(got):
    """A CI run as a log tab shows it: the run, then each job
    with how it ended and the end of its log, the lines above that a failure
    named, as aerie ci-log prints them."""
    r = got.get("run") or {}
    out = [f"{r.get('name', '')} #{r.get('id', '')} on {r.get('branch', '')}: {r.get('conclusion', '')}  {r.get('url', '')}", ""]
    for j in got.get("jobs") or []:
        out.append(f"== {j.get('name', '')}: {j.get('conclusion', '')}"
                   + (f", at {j['failed_step']}" if j.get("failed_step") else ""))
        if j.get("earlier"):
            out += ["-- earlier, the lines that named a failure:", j["earlier"], "-- the end of its log:"]
        if j.get("log"):
            out.append(j["log"])
        out.append("")
    return "\n".join(out)


def _room_loop():
    """Every hour, a node whose Docker disk has fallen under twice the floor
    gets its build cache a week old and its images no container has used
    for two weeks pruned, before the bell's floor is reached;
    what Docker said it freed goes to the controller's log (aerie logs), the
    prune itself to the audit log. Nothing a container
    uses is touched, and a node with room is left alone. A node whose cache
    store is as short gets the projects' build caches (Gradle's, npm's,
    pub's: whatever a build keeps under AERIE_CACHE) that no job has
    used for two weeks cleared by a cache-clear job, its log
    on the Jobs page. A node whose homes' disk is past 90% gets its idle
    phones' quick-boot snapshots removed by a phones-idle job."""
    while True:
        time.sleep(3600)
        try:
            for n in nodes.node_list():
                if n["kind"] != "agent" or not n.get("live"):
                    continue
                if nodes.room_short(n["id"], nodes.room_floor_for(n) * 2, ("cache",)):
                    r = nodes.job_add("operator", {"node": n["id"]}, "cache-clear",
                                      {"older_days": CACHE_KEEP_DAYS})
                    print(f"[room] {n.get('name') or n['id']}: build caches unused for "
                          f"{CACHE_KEEP_DAYS} days: {r.get('error') or 'clearing'}", flush=True)
                # The phones' quick-boot snapshots, where the homes' disk is
                # past 90%: every project's not started for a week, the
                # phones themselves and their data kept.
                if nodes.homes_full(n["id"]):
                    r = nodes.job_add("operator", {"node": n["id"]}, "phones-idle",
                                      {"older_days": PHONE_SNAPSHOT_DAYS})
                    print(f"[room] {n.get('name') or n['id']}: idle phones' quick-boot snapshots: "
                          f"{r.get('error') or 'removing'}", flush=True)
                why = nodes.room_short(n["id"], nodes.room_floor_for(n) * 2)
                if not why:
                    continue
                with devapp.on_node(n["id"]):
                    said = {k: devapp.prune(k) for k in ("cache", "unused")}
                db.audit(product.COMMAND, "room-prune", n.get("name") or n["id"], {"kinds": sorted(said)})
                for k, v in said.items():
                    print(f"[room] {n.get('name') or n['id']}: pruned {k}: "
                          f"{v.get('error') or (v.get('out') or 'nothing').splitlines()[-1][:200]}", flush=True)
        except Exception as e:                                       # noqa: BLE001 (the loop must live)
            print(f"[room] {type(e).__name__}: {e}", flush=True)


def _tls_issue():
    """A Let's Encrypt certificate for the Connection section's hostname
    asked for now (tls.issue_acme), by a DNS-01 record through the
    Cloudflare API token with nginxproxy's hooks: {ok, started} or {error}."""
    if tls.mode_of(settings.get) != "acme":
        return {"error": "the Connection section is not set to a Let's Encrypt certificate"}
    token = settings.secret("cf_api_token")
    if not token:
        return {"error": "a DNS-01 challenge writes the record through Cloudflare's API: set the Cloudflare API token under Reach from outside first"}
    import acme as acme_mod                                     # noqa: PLC0415

    def present(kind, name, tok, value):
        del kind, tok
        err = nginxproxy._cf_txt(token, f"_acme-challenge.{name}", value)
        if err:
            raise acme_mod.AcmeError(f"Cloudflare refused the record: {err}")
        time.sleep(15)

    def cleanup(kind, name, tok, value):
        del kind, tok
        nginxproxy._cf_txt(token, f"_acme-challenge.{name}", value, delete=True)
    return tls.issue_acme(settings.get, nginxproxy.ACME_DIRECTORY, nginxproxy._acme_account_pem(), present, cleanup)


def _tls_names(host=""):
    """What the install's own certificate names: the
    Connection section's hostname, the tunnel's, the machine's own name and
    addresses, and the Host the request came to."""
    out = [str(settings.get("tls_host") or ""), str(settings.get("tunnel_host") or ""),
           socket.gethostname(), host.split(":")[0] if host else ""]
    with contextlib.suppress(OSError):
        for info in socket.getaddrinfo(socket.gethostname(), None):
            out.append(info[4][0])
    seen, keep = set(), []
    for n in out:
        n = n.strip().lower()
        if n and n not in seen and not n.startswith("127.") and n != "::1":
            seen.add(n); keep.append(n)
    return keep


def _givers_said(project, me):
    """Who has given this project a token: [{uid, name, login, host,
    mine, live}], never the token."""
    names = {u.get("uid"): u.get("name") for u in users.all_users() if u.get("uid")}
    out = []
    for uid, fid in gitcreds.givers(project):
        fg = accountkeys.forge_of(uid, fid) or {}
        # ...and its entry's id, so the page does not offer the token this
        # space already uses as another to use instead.
        out.append({"uid": uid, "id": fid, "name": names.get(uid) or "an account that is gone", "login": fg.get("login", ""),
                    "host": fg.get("host", ""), "mine": uid == me, "live": logins.live(uid)})
    return out


_BRIEF_TOKENS = {}      # project -> (at, tokens): what the briefing takes, for the picker


def _briefing_tokens(name):
    """About how many tokens the block a session is handed takes (bytes over
    four), assembled at most every two minutes per project: the chooser
    says when a model's context cannot hold it."""
    at, n = _BRIEF_TOKENS.get(name) or (0, 0)
    if time.time() - at > 120:
        try:
            n = len(preamble.block(name).encode("utf-8")) // 4
        except Exception:                                          # noqa: BLE001 (a guess, said as one)
            n = 0
        _BRIEF_TOKENS[name] = (time.time(), n)
    return n


def _router_on(name):
    """The nodes whose model router allows this space, deployed or not:
    granted where the router lives (its page) or on Roles, said in the
    space's settings read-only."""
    return [{"node": nid, "name": (nodes.node(nid) or {}).get("name") or nid, "deployed": bool(rec.get("deployed"))}
            for nid, rec in router._load().items() if str(name) in (rec.get("projects") or {})]


def _router_row(name):
    """{models, spend, rate, briefing_tokens} for a project a router allows,
    or None; cheap, since the record is one small file read on every poll
    and the briefing's size is kept for two minutes."""
    models = router.models_for(name)
    if not models:
        return None
    return {"models": [{"id": m["id"], "provider": m.get("provider", ""), "context": m.get("context", 0),
                        "in_cost": m.get("in_cost", 0), "out_cost": m.get("out_cost", 0), "walked": bool(m.get("walked"))} for m in models],
            "spend": router.spend_for(name), "rate": router.rate_for(name), "briefing_tokens": _briefing_tokens(name)}


def _name_of_uid(uid):
    return next((u.get("name") for u in users.all_users() if u.get("uid") == uid), "") or ""


def _token_said(project, me):
    """What git work by `me` on this project runs with (gitcreds.usable),
    the giver named rather than numbered."""
    u = gitcreds.usable(project, me)
    names = {x.get("uid"): x.get("name") for x in users.all_users() if x.get("uid")}
    return {**u, "name": (names.get(u.get("by")) or "") if u.get("by") else ""}


def _attention(who):
    """The bell's rows about nodes and spaces for this account
    (_attention_rows), less what it has put away (bellseen.py): an update to
    a version it dismissed, until a newer one is out. (rows, how many are
    put away)."""
    return bellseen.filter_rows(users.uid_of(who), _attention_rows(who))


def _attention_rows(who):
    """The bell's rows about nodes: an agent behind or from another window
    (nodes.attention) for whoever manages nodes, and a node with a
    toolchain behind what is out, Claude Code among them
    (toolchains.attention), for whoever may install toolchains on it."""
    # A release's APK the controller could not sign, or would not be able
    # to (releasesign.attention), for whoever sees the project: said
    # before the release, not after it went out without one.
    signs = releasesign.attention([p for p in releasesign.projects_fn() if users.may_see(who, p)])
    # ...and a release short of a file its project says it carries,
    # for whoever sees the project.
    signs += releasefiles.attention([p for p in releasesign.projects_fn() if users.may_see(who, p)])
    # ...and a project whose git access went with an account's key store,
    # for whoever sees it.
    signs += gitcreds.gone_rows([p for p in gitcreds.gone_projects() if users.may_see(who, p)])
    # ...and an empty project an older release left beside its repository's,
    # for whoever may delete it.
    signs += [{"kind": "project-leftover", "id": key, "key": f"leftover:{key}", "project": key,
               "repo": d, "in": repos.project_of(d),
               "why": f"it is empty: {registry.label(d)} went into {registry.label(repos.project_of(d))} "
                      "when it was made, and this one was left beside it by a bug in 0.8.0"}
              for key, d in repos.leftovers()
              if users.may_see(who, key) and (users.is_admin(who) or membership.may_manage(who, key))]
    if NODES_DOWN:
        return signs
    where = {p: (pr.get("node") or "") for p, pr in prefs.all_projects().items()}
    # The sessions an outage of this controller held come first, for
    # their own account or an administrator: stopped work waiting on a
    # person, where the rest is an update that can wait (seen fourth, under
    # the fold of the bell, in the walk of 15 Oct).
    # ...then a session working with no word from its hooks: nothing
    # AerieOS refuses is being refused there.
    rows = (_held_rows(who) + _unguarded_rows(who)
            + ([] if users.may(who, "node") else nodes.attention(where)
               # ...and a node that refused this controller's bundle.
               + nodes.bundle_attention() + _token_rows()
               # ...and a newer release for a bare-metal install, or the
               # restart that finishes one an AerieOS machine has written.
               + releasecheck.attention(_own_node_id(), _own_os())
               # ...and the registry's image for this version not the one
               # its signed release names, on the container edition.
               + apps.image_attention(_own_node_id())
               # ...and a disk failing or hot, a pool not online, an array
               # slot gone, on the controller's own machine.
               + nodes.storage_attention()
               # ...and its UPS on battery or its own packages' updates.
               + nodes.power_attention()
               # ...and a backup that failed or went stale.
               + nodes.backup_attention()
               # ...and a move's landing cut midway.
               + move.cut_landing_rows())
            # ...and a node short of disk or memory, for whoever
            # manages nodes: what is short, on the Storage page's terms.
            + ([] if users.may(who, "node") else nodes.room_attention(
                room_floor_gb(), room_mem_pct(),
                label=lambda r: {"root": "its root filesystem", "docker": "Docker's images and build cache"}.get(r, f"its {r} store")))
            + [a for a in toolchains.attention(where) + toolchains.agent_attention(where)
               if not users.may_node(who, "toolchains-write", a["id"])]
            # ...and a pack the vetted catalog withdrew that this install holds.
            + ([] if users.may(who, "toolchains-write") else catalogindex.attention(list(toolpacks.packs())) + toolpacks.unfit())
            # ...and a node's nginx behind the newest line (nginxproxy.attention),
            # for whoever may act on the Docker tab, which Update is.
            + ([] if users.may(who, "docker-write")
               else nginxproxy.attention(lambda nid: nginxproxy.deployed(devapp, nid)) + nginxproxy.acme_rows()
               # ...and a scanner run that failed, or a node behind the
               # newest scanner versions (scanners.attention).
               + scanners.attention()
               # ...and a container whose registry image moved (imagecheck).
               # ...or whose entry names another image than it runs.
               + imagecheck.attention(lambda nid: (nodes.node(nid) or {}).get("name") or nid,
                                      allowed=lambda p: users.may(who, "docker-write", p) == ""
                                      if p and users.may_work(who, p) else users.is_admin(who),
                                      entries=containers.entries_behind())
               # ...and a copy or move that did not happen (relocate.py).
               + relocate.attention(lambda nid: (nodes.node(nid) or {}).get("name") or nid))
            # ...and a schedule whose last run failed or was skipped,
            # for whoever may read the Schedules page.
            # ...and a space's own, for whoever works on that space.
            + schedules.attention(_job_state, shown=(None if not users.may(who, "schedules-read") else
                                                     lambda s: bool(s.get("space")) and users.may_work(who, s.get("project") or "")))
            # ...and an environment whose workloads are stuck or short,
            # for whoever reads its space's Deploy section.
            + kubeview.attention(lambda space: not users.may(who, "deploy-read", space))
            + signs)
    return rows


def gpu_container_why(project, node_id):
    """Why a container of `project` on that node cannot be given its NVIDIA
    card, or "": the project's setting and the node's switch, which
    speak for containers as they do for sessions, then what the node's
    Installed page holds (the driver running the card, the container
    toolkit, Docker's runtime)."""
    who = gpu_for(project, node_id)
    if who == "project":
        return "this space's settings say the node's GPU is not for it (The node's GPU)"
    n = nodes.node(node_id) if node_id and not NODES_DOWN else None
    if who == "node":
        return f"{n['name'] if n else 'its node'}'s GPU is switched off for sessions and jobs (Nodes page, GPU)"
    return toolchains.container_why(n)


# Sessions sitting on Claude Code's own permission prompt, set by the
# session's Notification hook (hooks.py "asking") under its account and its
# tmux name. The pane title cannot say it: a prompt reads as waiting, like a
# session with nothing to do. Gone once it works again, its turn ends or it
# is sent a prompt; "working" counts only a few seconds after the mark,
# since the title can still carry the spinner as the prompt appears.
ASKING = {}
ASKING_SETTLE = 4


def asking_set(project, uid, text="", agent="", slot=1):
    ASKING[(uid, tmux_name(agents.session_name(agent, project, slot)))] = {"at": time.time(), "text": str(text or "")[:300]}


def asking_clear(project, uid, agent="", slot=1, older=0):
    """The mark taken off, or with `older` only one set that many seconds ago
    or more: a tool's own hook is heard just before its question is asked."""
    key = (uid, tmux_name(agents.session_name(agent, project, slot)))
    if older and time.time() - (ASKING.get(key) or {}).get("at", 0) < older:
        return
    ASKING.pop(key, None)


# What another agent's session is doing, as its hooks said it:
# working from the prompt its turn began on, waiting once the turn ended.
# Claude's reads its pane title, which no other agent's carries.
AGENT_STATE = {}


def agent_state_set(project, uid, agent, state, slot=1):
    """What its hooks said, or with no state nothing: a session just started
    is not still at work on what the one before it was ended in."""
    key = (uid, tmux_name(agents.session_name(agent, project, slot)))
    if not state:
        AGENT_STATE.pop(key, None)
        return
    AGENT_STATE[key] = {"state": state, "at": time.time()}


# How long what its hooks last said stands by itself: a screen is known to be
# at work ten seconds into a turn and at rest twenty after it (the node's
# Screens), and either is told within two more.
SCREEN_SETTLE = 40


def _hooks_state(uid, name, works=None):
    """Working or waiting for an agent whose state is what its hooks last
    said, beside what its node reads off its screen (`works`, None where
    that is not known). A turn stopped with Escape runs no hook, nor does a
    question of its own that no hook is for (an account's limit), and either
    read as working until the next prompt: one said to be working whose
    screen has been still since is waiting. One nothing was said of, since
    this controller started in the middle of its turn or its hooks are not
    run any more, is what its screen says."""
    said = AGENT_STATE.get((uid, tmux_base(name)))
    if not said or (works and turns.unheard(f"{uid}~{tmux_base(name)}")):
        return "working" if works else "waiting"
    if said["state"] == "working" and works is False and time.time() - said["at"] > SCREEN_SETTLE:
        return "waiting"
    return said["state"]


# Which conversation each agent session is in: said at its start where it
# resumes one (the terminal's argument names it), and by its hooks with the
# prompt that begins each turn: so one live in one slot is not resumed into
# another, and the chooser shows it as running rather than offering it.
# Kept in a file as well, since a controller restart (every update) forgot
# every session's, and until its next prompt an idle session's conversation
# was offered under Resume and could be started a second time.
AGENT_CONV = {}
_CONV_ID = re.compile(agents.agentids.CONV)
AGENT_CONV_FILE = "agent-conv.json"


def _agent_conv_save():
    with contextlib.suppress(OSError):
        write_json(STATE / AGENT_CONV_FILE, [[u, n, c] for (u, n), c in AGENT_CONV.items()])


def agent_conv_load():
    """What the last run knew of each session's conversation, read once at
    start (wire); a session that has ended meanwhile is not in the rows,
    so a stale entry is never a running one."""
    try:
        rows = json.loads((STATE / AGENT_CONV_FILE).read_text())
    except (OSError, ValueError):
        return
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, list) and len(r) == 3 and all(isinstance(x, str) for x in r) and _CONV_ID.fullmatch(r[2]):
            AGENT_CONV[(r[0], r[1])] = r[2]


def agent_conv_set(project, uid, agent, slot, conv):
    if _CONV_ID.fullmatch(str(conv or "")):
        key = (uid, tmux_name(agents.session_name(agent, project, slot)))
        if AGENT_CONV.get(key) != str(conv):
            AGENT_CONV[key] = str(conv)
            _agent_conv_save()


def agent_conv_clear(project, uid, agent, slot):
    """A session started fresh under this name is in no conversation the
    one before it was."""
    if AGENT_CONV.pop((uid, tmux_name(agents.session_name(agent, project, slot))), None) is not None:
        _agent_conv_save()


def agent_conv_drop(session):
    """A session ended by its name, whoever's: its conversation runs nowhere.
    The owner's sessions carry no account prefix, so a bare name is the
    owner's, as the rows read it; keyed on the prefix alone, the owner's
    record outlived every session they ended, and its conversation was
    refused as running until a fresh start in that slot."""
    owner = tmux_owner(session) or users.owner_uid()
    slot_hold_drop(session)
    if AGENT_CONV.pop((owner, tmux_base(session)), None) is not None:
        _agent_conv_save()


def session_state(uid, name, title, works=None):
    """(state, task) for an agent's session, or "asking" while it waits on
    its permission prompt, the prompt's words as the task. Working and
    waiting are what its hooks last said (_hooks_state), or, for an agent whose row says so
    (state_from title), what the title its program sets on its pane says
    (title_state): one program's title is no other's, and a session read
    as waiting when it was working would call a person for nothing. One
    whose hooks have no word for its question says it at the head of its
    title, by the marks its row names (agent.asking)."""
    agent, _stem = agents.of_session(tmux_base(name))
    marks = tuple((getattr(agent, "asking", None) or {}).get("title") or ())
    said = "waiting for you to answer it in its terminal"
    if marks and str(title or "").startswith(marks):
        return "asking", (ASKING.get((uid, tmux_base(name))) or {}).get("text") or said
    if agent and agent.state_from != "title":
        k = (uid, tmux_base(name))
        a = ASKING.get(k)
        if a:
            return "asking", a["text"] or said
        return _hooks_state(uid, name, works), ""
    state, task = title_state(agent, title)
    k = (uid, tmux_base(name))
    a = ASKING.get(k)
    if a:
        if state == "working" and time.time() - a["at"] > ASKING_SETTLE:
            ASKING.pop(k, None)
        else:
            return "asking", a["text"] or said
    return state, task


def session_folded(name):
    """How the agent of the session called this folds a long line typed into
    its input box, as its row says (agent.pasted): the start of the
    placeholder it shows, which counts as the line's echo (notify.tell), ""
    for an agent that shows the line itself or a session that is no agent's."""
    return getattr(agents.of_session(tmux_base(name))[0], "pasted", "") or ""


def title_state(agent, title):
    """(state, task) for an agent's pane title, "working" or "waiting", by
    the marks its row says its program sets there (agent.title): a frame of
    its working mark at the head is working; the words after a mark are the
    task. A title its program never set (tmux's hostname default) carries
    no task, nor does the one it sets before it has one (fresh), which is a
    name. An agent whose row says no marks is waiting with no task."""
    t = getattr(agent, "title", None) or {}
    working, waiting = tuple(t.get("working") or ()), tuple(t.get("waiting") or ())
    title = str(title or "")
    busy = bool(working) and title.startswith(working)
    task = title.lstrip("".join(working + waiting) + " ").strip()
    if not (working + waiting and title.startswith(working + waiting)) or (t.get("fresh") and task == t["fresh"]):
        task = ""
    return ("working" if busy else "waiting"), task


# The `u:<uid>:` a browser may have sent on a terminal argument, which is
# stripped before the real one is put on. Anchored, so it can only ever take
# a prefix off the front.
_ARG_OWNER = re.compile(r"^u:[^:]*:")
# `:n:NODE` on a claude: argument: which of the project's nodes the person
# picked for this session. Read here and taken off before the proxy,
# since bb-tty on the node reads the argument's tail by suffix (:r:, :b:)
# and would take the node for part of the project's name.
# A suffix and nothing else: at the argument's end or before another
# one-letter suffix. Found anywhere, `claude:n:x:victim` was checked as the
# space n and sent on, with `:n:x` taken off, as the space victim.
_ARG_NODE = re.compile(r":n:([A-Za-z0-9_-]+)(?=$|:[a-z]:)")


def _arg_node(arg):
    m = _ARG_NODE.search(arg or "")
    return m.group(1) if m else ""


def term_args_refused(args):
    """Why a terminal request's `arg`s are not one argument the door can
    hold to, or "": more than one (the door reads the first and each was
    stamped and sent, a session token minted for the space each named), or
    one whose space is another once its node is taken off, which is how it
    is sent."""
    if len(args) > 1:
        return "a terminal takes one argument"
    arg = _ARG_OWNER.sub("", args[0]) if args else ""
    if arg and _arg_project(_ARG_NODE.sub("", arg)) != _arg_project(arg):
        return "that terminal's argument names a node where its space belongs"
    return ""


# `ctr:NAME:INSTANCE:CONTAINER`: a shell inside one container of a dev
# instance, NAME the project or the container written here
# whose instance it is. Names in the shapes docker and the store allow and
# nothing else, since each reaches docker exec on a node.
_ARG_CTR = re.compile(r"^ctr:([A-Za-z0-9][A-Za-z0-9._-]*):([A-Za-z0-9][A-Za-z0-9._-]*):"
                      r"([A-Za-z0-9][A-Za-z0-9_.-]*)$")


# `log:ctr:NAME:INSTANCE:CONTAINER`: a container's log in a dock tab,
# followed on its node by docker logs as the docker account.
_ARG_LOGCTR = re.compile(r"^log:ctr:([A-Za-z0-9][A-Za-z0-9._-]*):([A-Za-z0-9][A-Za-z0-9._-]*):"
                         r"([A-Za-z0-9][A-Za-z0-9_.-]*)$")


# `pod:REPOSITORY:ENVIRONMENT:POD[:CONTAINER]`: a shell in a pod of one of
# a space's Kubernetes environments, opened by the controller with the
# environment's deployer (kubeexec.py). Names in the shapes Kubernetes allows.
_ARG_POD = re.compile(r"^pod:([A-Za-z0-9][A-Za-z0-9._-]*):([a-z0-9][a-z0-9-]{0,23}):([a-z0-9][-a-z0-9.]{0,252})"
                      r"(?::([a-z0-9][-a-z0-9]{0,62}))?$")


# `vm:PROJECT:NAME`: a VM's serial console, opened on its node's
# container terminal server, as the jobs account, with virsh console.
_ARG_VM = re.compile(r"^vm:([A-Za-z0-9][A-Za-z0-9._-]*):([a-z0-9][a-z0-9-]{0,30})$")


def vm_target(project, name):
    """Where a VM's console opens: its node's container terminal server,
    which runs as the jobs account the VM was made by. A refusal says why,
    in ctr_target's words."""
    rec = next((v for v in vms.view({project}) if v.get("name") == name), None)
    if not rec:
        return {"where": "refused", "name": name, "why": f"{project} has no VM called {name}"}
    if rec.get("state") != "running":
        return {"where": "refused", "name": name, "why": f"{name} is {rec.get('state')}, and a console opens on a running VM"}
    nid = rec["node"]
    n = nodes.node(nid) if not NODES_DOWN else None
    if not n:
        return {"where": "refused", "name": name, "why": f"{name}'s node is not on record here"}
    nm = n.get("name") or nid
    se = (n.get("reported") or {}).get("session")
    if nodes.reachable(n):
        why = f"{nm}, where {name} runs, is not answering now"
    elif not isinstance(se, dict) or not se.get("ctr"):
        why = (f"{nm} cannot open a console: {se['ctr_why']}" if isinstance(se, dict) and se.get("ctr_why")
               else f"{nm} has not set up its container terminal yet; try again in a minute")
    else:
        return {"where": "node", "id": nid, "name": nm, "host": nodes.route_host(nid),
                "screen": int(se.get("screen") or SCREEN_PORT),
                "boot": str(se.get("boot") or ""), "domain": rec["domain"], "term": True}
    return {"where": "refused", "name": nm, "why": why}


def _ctr_owner(name, instance):
    """The project a container's terminal is for: the one its instance
    belongs to (devapp.owner_of), "" for nobody's."""
    return devapp.owner_of(name, instance) or ""


def _arg_project(arg):
    """The project a terminal argument is about, or "" (the workspace
    shell, a named scratch session)."""
    m = _ARG_CTR.match(arg or "") or _ARG_LOGCTR.match(arg or "")
    if m:
        return _ctr_owner(m.group(1), m.group(2))
    m = _ARG_VM.match(arg or "")
    if m:
        return m.group(1)
    if agents.of_arg(arg)[0]:
        return agents.project_of_arg(arg)
    if arg.startswith("shell:"):
        return arg[len("shell:"):]
    if arg.startswith("sh:"):
        return arg.split(":", 2)[2] if arg.count(":") >= 2 else ""
    return ""


_hello_asked = {}


def _own_machine_hello():
    """The controller's own machine asked for a hello now: a record its
    agent follows (the other mounts, the backups) changed."""
    if NODES_DOWN:
        return
    for n in nodes.node_list():
        if nodes.own_machine(n):
            nodes.ask_hello(n["id"])


def _ask_hello(nid):
    """A fresh census from a node a session was just refused on, at most
    once a minute: the census rides hello every ten minutes, and the retry
    a person makes ten seconds later should reason about the node as it is."""
    now = time.time()
    if now - _hello_asked.get(nid, 0) >= 60:
        _hello_asked[nid] = now
        nodes.ask_hello(nid)


def session_target(project, claude=False, node="", uid=""):
    # `claude` is a question of its own. A project's SHELL follows its node
    # (the tree is that machine's mount and its toolchains are what a build
    # there uses), and a project with NO node still gets a shell here, on the
    # same share. What it does not get is a coding agent session: this container
    # carries no coding agent, so the answer is a
    # refusal that says what to do rather than a conversation that cannot
    # build anything.
    """Where a session on this project runs (roadmap #24, phase 10b):

        {"where": "local"}                                   (this container)
        {"where": "node", "id", "name", "host", "screen", "boot", "term"}
        {"where": "refused", "name", "why"}                  (bound to a node
                                                              that cannot take one)

    A project bound to a node whose census says the session half is up and
    whose synced copy of the project is there gets its session THERE. One
    bound to a node that is offline, runs no sessions or has no copy yet is
    REFUSED rather than quietly started here: a session started on the
    wrong machine has the wrong toolchains and its transcripts land in the
    wrong home, and switching later splits a conversation across two boxes. The sentence says which
    of the three it was and what fixes it. A project with no node keeps its
    session here, as it always has.

    Two of the refusals are PASSING (the node is rebooting, or it just
    came up and its network mount has not landed), and the sentence for
    those says to wait, not to unbind the node: the operator who rebooted
    the sandbox and met "add the mount... unbind the node" had nothing to
    add and nothing to unbind. The census is asked for again on the
    strength of any refusal it decided, so the next look is current.

    A Claude session has no second place to run: this container carries no
    Claude Code, so a refusal is the whole answer and the sentence has to
    carry what to do about it. A SHELL still falls back here, which is what
    keeps the tree, the linters and git reachable while a node is away.
    """
    # The space by the name it is shown under, in every sentence a person
    # reads: after a move landed without its repositories a card named its
    # space by its folder's name here and by its own everywhere else.
    said = roles.shown(project)
    with timing.timed("session_target:prefs"):
        pf = prefs.get(project) if project else None
    nid = (pf or {}).get("node") or ""
    # The node the person picked, when it is one the project works on;
    # any other name falls to the primary rather than to a refusal,
    # since the pick came off a list this side drew.
    if node and node in ((pf or {}).get("nodes") or []):
        nid = node
    # ONE SENTENCE, and not a red one on the page: a project with no node is
    # a normal state, not a fault. `name` is what tells the two apart
    # downstream (empty here, the node's name when a node refused), so the
    # row can say this plainly and keep red for the machine that is broken.
    no_node = {"where": "refused", "name": "",
               # The row says it whole, the fact and then what to do about
               # it (no tooltip carries a second half any more).
               "why": "no node to run a coding agent's session on: pick one in the space's settings, or enroll "
                      "one on the Nodes page under Machines"} if claude \
        else {"where": "local"}
    if not nid or NODES_DOWN:
        return no_node
    with timing.timed("session_target:node"):
        n = nodes.node(nid)
    if not n or n.get("kind") == "local":
        return no_node
    name = n.get("name") or nid
    rep = n.get("reported") or {}
    se = rep.get("session")
    passing = waiting = False
    if nodes.host_only(n):
        # Made hosting-only after the project named it: no session goes
        # there, whatever the settings still say.
        why = (f"{name} hosts containers only, so no session runs there: pick another node in "
               f"{said}'s settings")
    elif n.get("state") == "retired":
        # Un-enrolled: the fact first, then what to do
        # about it, both on the row.
        why = (f"{name} was removed from the Nodes page. Pick another node in {said}'s settings, "
               "or enroll it again")
        passing = True          # its own sentence says the way on
    elif n.get("state") == "draining":
        # Paused: what runs there goes on, and nothing new starts.
        why = (f"{name} is paused and takes no new work: Take work again on its row on the Nodes page, "
               f"or pick another node in {said}'s settings")
    elif n.get("state") == "online" and (pw := nodes.power_pending(nid)):
        # On its way down: no session starts on a machine about to go.
        going = "restarting" if pw["what"] == "reboot" else "shutting down"
        why = (f"{name} is {going}" + (f", once what it is running has ended ({', '.join(pw['waiting'])})" if pw["waiting"] else "")
               + (f"; {said}'s session starts when it is back" if pw["what"] == "reboot" else ""))
        passing = True
        waiting = pw["what"] == "reboot"
    elif n.get("state") != "online":
        why = f"{said}'s sessions run on {name}, which is {n.get('state') or 'not online'}"
    elif n.get("live") is False and _reconnecting(n):
        # The controller has just started and this node was here a moment
        # before: its agent dials in again on its own schedule (two minutes,
        # some days). Said quietly, as a wait, rather than in red as a node
        # that is down.
        why = f"{name} is reconnecting after the controller restarted"
        passing = waiting = True
    elif n.get("live") is False:
        # The agent has stopped dialing in: a reboot, an update, a machine
        # that is off. Its tmux sessions are still there when it comes
        # back, and the button comes back with it; nothing to change.
        seen = int((n.get("agent") or {}).get("last_seen") or 0)
        ago = int(time.time() - seen) if seen else 0
        when = (f"{ago // 60} minutes ago" if ago >= 120 else f"{ago} seconds ago") if seen else "never"
        why = (f"{said}'s sessions run on {name}, whose agent is not answering, last heard "
               f"from {when}. If it is restarting, its sessions are back when it dials in")
        passing = True
    elif not isinstance(se, dict):
        why = (f"{said}'s sessions run on {name}, which has not reported a "
               "session half yet; give it a moment, or provision it with "
               "--session-user")
    elif not se.get("up") and str(se.get("why") or "").startswith("no session account"):
        # Enrolled with no account for a session to be: nothing of the
        # machine is down, and only a run of what enrolled it gives it one.
        why = (f"{said}'s sessions run on {name}, which has no account for them to run as: run the script that enrolled it "
               "there again with --session-user and a name no account there has, or pick another node in the space's settings")
        passing = True
    elif not se.get("up"):
        why = (f"{said}'s sessions run on {name}, which runs none yet"
               + (f": {se['why']}" if se.get("why") else
                  "; provision it with --session-user"))
        _ask_hello(nid)
        # A node that has just come back says what it runs a minute or two
        # after it is online (its first census is taken before its session
        # half is up): a wait, said as one, where the row read as a node
        # that cannot run a session and gave no sign it would.
        if isinstance(se.get("up_s"), int) and 0 <= se["up_s"] < 600:
            why = (f"{name} has just come back and is still saying what it runs; "
                   f"{said}'s session starts once it has, in a minute or two")
            passing = waiting = True
    elif (n.get("config") or {}).get("leaving") or ((n.get("config") or {}).get("workspace") or "sync") != "sync":
        # Off its synced copy, or on the way off it: nothing to open a
        # session on, and its row on the Nodes tab is the way back.
        why = (f"{said}'s sessions run on {name}, which "
               + ("is leaving its synced copy: what is left there is going up to the controller"
                  if (n.get("config") or {}).get("leaving") else "holds no spaces now")
               + ". Its row on the Nodes page moves it to a synced copy again,"
               " or bind the space to another node")
    elif not ((rep.get("sync") or {}).get(project) or {}).get("ready"):
        # A synced copy that is not there yet: a session started now
        # would open an empty or half-copied tree.
        got = (rep.get("sync") or {}).get(project) or {}
        why = (f"{project} is being copied to {name}"
               + (f" ({got['copying']} files to go)" if got.get("copying") else "")
               + (f": {got['error']}" if got.get("error") else "")
               + "; the session starts once the copy is there")
        passing = waiting = True
    elif uid and (wt := wssync.worktree_unit(project, uid)) \
            and not ((rep.get("sync") or {}).get(wt) or {}).get("ready"):
        # ...and this account's own worktree of it: a session that
        # opened before it arrived made none of its own there and worked in
        # the owner's tree instead.
        why = (f"your worktree of {project} is being copied to {name}; "
               "the session starts once it is there")
        passing = waiting = True
    elif nodes.own_machine(n) and not (rep.get("isolation") or {}).get("sessions"):
        # The controller's own machine: a session there runs inside
        # the wall around the controller or not at all, and bb-session's
        # check, which its census carries, says what keeps the wall down.
        why = (f"{name} is this controller's own machine, and the wall between its sessions and the controller "
               f"is not in force: {((rep.get('isolation') or {}).get('why') or 'not reported yet').rstrip('.')}")
    elif not se.get("boot"):
        # Without the node's boot the page would stamp this container's into
        # the tab, and bb-tty there would refuse every reconnect as a stale
        # tab (bug #56): a loop, not a session. Dead button, plain reason.
        why = (f"{said}'s sessions run on {name}, whose agent could not read that machine's "
               "boot, which a session's terminal there is checked against")
    else:
        return {"where": "node", "id": nid, "name": name, "host": nodes.route_host(nid),
                "screen": int(se.get("screen") or SCREEN_PORT),
                "boot": str(se.get("boot") or ""), "term": True}
    return {"where": "refused", "name": name, "waiting": waiting,
            "why": why + ("." if passing else
                          ". Sessions run on a node and nowhere else, so the way on is that "
                          "machine coming back, or another node in the space's settings.")}

def ctr_target(name, instance):
    """Where a container's Shell runs: on the machine its
    instance is on, since docker exec reaches a daemon from its own host.

        {"where": "local"}                         (this container's daemon)
        {"where": "node", "id", "name", "host", "screen", "boot", "term"}
        {"where": "refused", "name", "why"}

    A hosting-only node runs no terminal server, so a container there has no
    Shell, said with the reason. Otherwise the node
    has to be up with its session half running, as for a Claude session,
    and the shell is its container terminal kind (ctr): as the docker
    account, which the session account is kept apart from.
    """
    nid = devapp.instance_node(name, instance) or ""
    n = nodes.node(nid) if nid and not NODES_DOWN else None
    if not n or n.get("kind") == "local":
        return {"where": "local"}
    nm = n.get("name") or nid
    se = (n.get("reported") or {}).get("session")
    if nodes.own_machine(n):
        # The container terminal runs from the job account's store, and that
        # account stays off docker here, so this machine has no Shell; its
        # log is read by the controller, as a node with no terminal's is.
        return {"where": "node", "id": nid, "name": nm, "term": False,
                "no_shell": f"{nm} is the controller's own machine, which opens no shell in a container"}
    # Its terminals still running the scripts from before this controller's
    # update, which may not know what this one asks of them: asked to
    # check in now, it takes the new ones within a poll, waited for here
    # rather than refusing with "try again in a minute".
    # A node that refused this controller's bundle is not waited for:
    # its terminals stay on the bundle it has, the shell opens from
    # that one, and the bell says why it keeps it.
    n = nodes.session_bundle_wait(nid, _ask_hello) or n
    se = (n.get("reported") or {}).get("session")
    if nodes.host_only(n):
        why = f"{nm} hosts containers only and runs no terminal, so a shell in this one opens on a node that runs sessions"
    elif nodes.reachable(n):
        why = f"{nm}, where this container runs, is not answering now"
    elif not isinstance(se, dict) or not se.get("up"):
        why = f"{nm} runs no terminal server yet" + (f": {se['why']}" if isinstance(se, dict) and se.get("why") else "")
    elif nodes.session_bundle_due(n):
        why = (f"{nm} has not taken this controller's update within 45 seconds of being asked: "
               "its agent may be busy restarting; its row on the Nodes page says when it is back")
    elif not se.get("ctr"):
        # The container terminal runs as the docker account; the session
        # ones as an account kept off docker, and it is set up after them.
        why = (f"{nm} cannot open a container's shell: {se['ctr_why']}" if se.get("ctr_why")
               else f"{nm} has not set up its container terminal yet; try again in a minute")
    else:
        # An account without a shell was refused before this: a container
        # terminal has no read-only kind.
        return {"where": "node", "id": nid, "name": nm, "host": nodes.route_host(nid),
                "screen": int(se.get("screen") or SCREEN_PORT),
                "boot": str(se.get("boot") or ""), "term": True}
    return {"where": "refused", "name": nm, "why": why}


# A session name without the account that owns it. Shell sessions are named
# `<uid>~shell-…` since roadmap #26 (two people opening a terminal on one
# project must not land in each other's), and every question of the form
# "does this project still have terminals open" is about the part after the
# `~`, whoever owns it.
_SESS_OWNER = re.compile(r"^u_[0-9a-f]{8}~")


def _chat_summary(who, ps):
    """{online, people, unread, rev} for the chat button, or {} for a
    principal that is not a person."""
    uid = users.uid_of(who)
    if not uid:
        return {}
    store = users.load()["users"]
    mine = (who or {}).get("name", "")
    others = {u.get("uid"): n for n, u in store.items()
              if u.get("uid") and n != mine}
    seen = users.prefs(who).get("chat_seen") or {}
    # A conversation is keyed by the other's uid where it is kept, and by
    # their name where the page draws it (its rows are data-who=NAME): the
    # count is handed over by name, so the person's row wears its pill.
    # What was said before this account existed is not news to it.
    since = (store.get(mine) or {}).get("created") or 0
    got = chat.unread(uid, list(others), [p["name"] for p in ps], seen, since=since)
    unread = {("dm:" + others.get(k[3:], k[3:]) if k.startswith("dm:") else k): n for k, n in got.items()}
    return {"online": [n for n in chat.online(_polls) if n != mine],
            "rev": chat.rev(),
            "unread": unread,
            # Everybody, not only who is here: a message waiting for somebody
            # who is away is most of what a history is for.
            "people": sorted(n for n in store if n != mine),
            # ...and when each was last here, for the name's "(3h ago)": the
            # newer of this run's polls and the time kept on the record.
            "seen": {n: int(max(_polls.get(n, 0), u.get("seen") or 0)) for n, u in store.items() if n != mine}}


def account_names():
    """{uid: account name} for every account that has an id."""
    return {u.get("uid"): n for n, u in users.load()["users"].items() if u.get("uid")}


def _term_arg(rest):
    """The `arg` a terminal request carries, with any owner stamp a browser sent
    taken off. "" when there is none."""
    _, sep, query = rest.partition("?")
    if not sep:
        return ""
    for kv in query.split("&"):
        k, eq, v = kv.partition("=")
        if k == "arg" and eq:
            return _ARG_OWNER.sub("", urllib.parse.unquote_plus(v))
    return ""


def _runner_level(who, inst):
    """This account's level on one runner: write, read or ""."""
    if users.is_admin(who) or not users.may_instance(who, "runner", inst):
        return "write"
    return "read" if roles.level_of(who, "runner", instance=inst) else ""


def _runners_for(who):
    """The CI runners this account may read, each with `may`, read or write
    (a role holds the CI runner area runner by runner)."""
    who = who or {}
    if not (users.is_admin(who) or roles.level_of(who, "runner")):
        return []
    lim = None if users.is_admin(who) else roles.nodes_for(who, "runner")
    out = []
    for r in runners.listing():
        inst = f"{r['id']}/{r['slot']}"
        if lim is None or inst in lim:
            out.append(dict(r, may=_runner_level(who, inst) or "read"))
    return out


def _session_visible(name, mine, seen, all_of_them):
    owner, base = tmux_owner(name), tmux_base(name)
    if owner:
        return owner == mine            # a shell belongs to exactly one account
    if all_of_them:
        return True
    # Unowned: a Claude session, or a terminal from before accounts. Judged by
    # the project in its name, which is what the account was or was not given.
    for pre in (*agents.prefixes(), "shell-"):
        if base.startswith(pre):
            # ...less the slot its name ends in (claude-app~2): the owner's
            # second session of an agent was on nobody's list.
            stem = agents._SLOT.sub("", base[len(pre):])
            return any(tmux_name(p) == stem or stem.startswith(tmux_name(p) + "-")
                       for p in seen)
    return False


_homes = {}


def home_for(uid):
    """Where that account's home is, from lib/common.sh's user_home.

    Shelled out to rather than reimplemented, because bb-tty calls the same
    function to decide where a terminal runs: two implementations of "where
    does this person's Claude login live" would eventually disagree, and the
    way you would find out is somebody signing in and the session not seeing
    it. Empty on any failure, which every caller reads as "the box's own".
    """
    lib = HERE.parent / "lib" / "common.sh"
    if not uid or not lib.is_file():
        return ""
    # Remembered, because this is on the status poll and the answer cannot
    # move: an account's home is derived from an id that never changes. The
    # first call per account also CREATES the directory, which is the other
    # reason not to do it fifteen times a minute per browser.
    if uid in _homes:
        return _homes[uid]
    r = run(["bash", "-c", f'. {shlex.quote(str(lib))}; user_home "$1"',
             "_", str(uid)], timeout=10)
    got = (r.get("out") or "").strip() if r.get("code") == 0 else ""
    if got:
        _homes[uid] = got
    return got


def tmux_base(name):
    return _SESS_OWNER.sub("", str(name))


def tmux_owner(name):
    m = _SESS_OWNER.match(str(name))
    return m.group(0)[:-1] if m else ""


# This container's tmux listed at most every TMUX_LOOK_S for what only draws:
# the status read and the revisions poll each forked two
# tmux processes, the poll every page makes every second and a half. What
# acts on a session (ending one, the compatibility hold) lists afresh, and
# an end here forgets the kept listing at once.
TMUX_LOOK_S = 2.0
_tmux_kept = {"at": 0.0, "out": None, "panes": None}
_tmux_kept_lock = threading.Lock()


def tmux_forget():
    """A session here started or ended: the next listing is a fresh one."""
    with _tmux_kept_lock:
        _tmux_kept.update(at=0.0, out=None, panes=None)


def _tmux_listing(kept):
    """(list-sessions' lines or None with no server, {name: active pane})."""
    now = time.monotonic()
    if kept:
        with _tmux_kept_lock:
            if _tmux_kept["out"] is not None and now - _tmux_kept["at"] < TMUX_LOOK_S:
                return _tmux_kept["out"], _tmux_kept["panes"]
    r = run(["tmux", "list-sessions", "-F", "#{session_name}\t#{session_attached}\t#{session_created}"],
            timeout=10)
    out = r["out"] if r["code"] == 0 else ""
    panes = session_cwds() if r["code"] == 0 else {}
    with _tmux_kept_lock:
        _tmux_kept.update(at=now, out=out, panes=panes)
    return out, panes


def tmux_sessions(kept=False):
    """This container's tmux sessions as rows. `kept` takes a listing up to
    TMUX_LOOK_S old, for a view's poll."""
    lines, panes = _tmux_listing(kept)
    rows = []
    for line in lines.splitlines():
        if "\t" in line:
            name, attached, created = (line.split("\t") + ["", ""])[:3]
            info = panes.get(name, {})
            # When it started, as a node's rows say, for the Sessions page's
            # Started column, which was blank for every one here.
            row = {"name": name, "attached": attached.strip() not in ("", "0"),
                   "cwd": info.get("cwd", ""),
                   "created": int(created) if created.strip().isdigit() else 0}
            # By the unprefixed name, the way node rows are read, so another
            # account's session here says whether it is working too.
            if agents.is_session(tmux_base(name)):
                uid = tmux_owner(name) or (users.uid_of(users.get(users.owner_name() or "")) if users.owner_name() else "")
                state, task = session_state(uid, name, info.get("title", ""))
                row["claude"] = {"state": state, "task": task, "conv": AGENT_CONV.get((uid, tmux_base(name)), ""),
                                 "heard": turns.heard_at(f"{uid}~{tmux_base(name)}")}
            rows.append(row)
    return rows


def my_agent_sessions(project, uid):
    """[(agent, slot, session row)] for every agent session of this account
    on this project, here and on the nodes."""
    owner = users.uid_of(users.get(users.owner_name() or "")) if users.owner_name() else ""
    stem = tmux_name(project)
    out = []
    for s in tmux_sessions() + node_tmux_sessions():
        real = s.get("node_name") or s["name"]
        base = tmux_base(real)
        a, st = agents.of_session(base)
        if a and st == stem and (tmux_owner(real) or owner) == uid:
            out.append((a.id, agents.slot_of(base), s))
    return out


_ARG_RESUME = re.compile(rf":r:({agents.agentids.CONV})")


def _slots_full(project, a, cap, mine, starting=0):
    """The sentence for an account whose every slot of an agent on a project
    is taken: by the sessions that run, and by the `starting` ones a slot
    was handed to a moment ago that are in no row yet."""
    running = len({n for ag, n, _s in mine if ag == a.id})
    yours = f"{running} of yours {'is' if running == 1 else 'are'} running"
    if starting:
        yours += f" and {starting} {'is' if starting == 1 else 'are'} starting"
    return (f"{project} lets each person run {cap} {a.name} session{'' if cap == 1 else 's'} at once "
            f"(its settings say how many), and {yours}: end one, or open it, to work here")


def slot_held(project, uid, arg):
    """A sentence when this account may not open the agent slot the argument
    names, "" when it may: a slot past the project's cap (unless it
    runs already, a cap lowered since), or a conversation that is running
    in another of its sessions, which two would write over each other."""
    a = agents.of_arg(arg)[0]
    if not a:
        return ""
    slot = agents.slot_of_arg(arg)
    mine = my_agent_sessions(project, uid)
    here = [s for ag, n, s in mine if ag == a.id and n == slot]
    cap = prefs.get(project).get("agent_slots") or prefs.AGENT_SLOTS
    if slot > cap and not here:
        return _slots_full(project, a, cap, mine)
    m = _ARG_RESUME.search(arg)
    if m:
        for ag, n, s in mine:
            if (ag, n) != (a.id, slot) and (s.get("claude") or {}).get("conv") == m.group(1):
                said = agents.get(ag).name + (f" {n}" if n > 1 else "")
                return (f"That conversation is running in your {said} session"
                        f"{' on ' + s['node'] if s.get('node') else ''}: open that one, "
                        "or end it first to resume it here")
        # One whose program goes on with a conversation only in the tree it
        # was recorded in: resumed in another slot it would open there and
        # work in the first one's tree, two sessions in one.
        if ((a.launch or {}).get("resume") or {}).get("same_tree"):
            was = transcripts.slot_of(uid, project, m.group(1), a.id)
            if was and was != slot:
                return (f"{a.name} goes on with that conversation only where it was recorded, "
                        f"in your {a.name + (f' {was}' if was > 1 else '')} session: resume it there")
    return ""


# The slots handed out and not yet seen running, {(uid, the project's
# session stem, agent id, slot): (when, project)}: a start is asked for
# before its tab opens, and its session is in nobody's rows until its node
# has reported it, so two starts a moment apart (two browsers, a phone and
# a desk) would both be answered the same free slot and open one session
# between them. Kept for as long as a start takes to show, in memory alone:
# a restart forgets them, and by then the rows say what runs.
SLOT_HOLD_S = 12
_SLOT_HOLDS = {}
_SLOT_LOCK = threading.Lock()


def _slot_holds(uid, project=None, agent=None):
    """The slots still held for this account, [(project, agent id, slot)];
    the expired ones go as it reads. Called with the lock held."""
    now = time.monotonic()
    for k in [k for k, (at, _p) in _SLOT_HOLDS.items() if now - at >= SLOT_HOLD_S]:
        del _SLOT_HOLDS[k]
    return [(p, ag, n) for (u, _stem, ag, n), (_at, p) in _SLOT_HOLDS.items()
            if u == uid and project in (None, p) and agent in (None, ag)]


def slot_holds(uid):
    """[{project, agent, slot}] held for this account now: the status
    answer's own, so every page of the account draws a slot just taken as
    taken."""
    with _SLOT_LOCK:
        return [{"project": p, "agent": ag, "slot": n} for p, ag, n in sorted(_slot_holds(uid))]


def slot_hold_drop(session):
    """A session ended by its name: the slot it was started in is free at
    once, not when its hold runs out."""
    base = tmux_base(session)
    a, stem = agents.of_session(base)
    if a:
        with _SLOT_LOCK:
            _SLOT_HOLDS.pop((tmux_owner(session) or users.owner_uid(), stem, a.id, agents.slot_of(base)), None)


def slot_take(project, uid, agent_id, conv=""):
    """The slot a new session of this account starts in, ({"slot": N}, 200):
    the lowest of the project's cap that neither runs nor was handed out in
    the last seconds, held from this answer so the next ask gets another.
    With a conversation to go on with, the slot it is resumed in: the same
    lowest free one, or, for an agent whose program goes on with a
    conversation only in the tree it was recorded in, that slot alone.
    ({"error": sentence}, 409) when there is none, in slot_held's words."""
    a = agents.get(agent_id)
    if a is None:
        return {"error": "no such coding agent"}, 400
    conv = str(conv or "")
    if conv and not _CONV_ID.fullmatch(conv):
        return {"error": "no such conversation"}, 400
    cap = prefs.get(project).get("agent_slots") or prefs.AGENT_SLOTS
    with _SLOT_LOCK:
        mine = my_agent_sessions(project, uid)
        running = {n for ag, n, _s in mine if ag == a.id}
        taken = running | {n for _p, _ag, n in _slot_holds(uid, project, a.id)}
        was = 0
        if conv and ((a.launch or {}).get("resume") or {}).get("same_tree"):
            was = transcripts.slot_of(uid, project, conv, a.id) or 0
        if was:
            if was in taken:
                return {"error": (f"{a.name} goes on with that conversation only where it was recorded, "
                                  f"in your {a.name + (f' {was}' if was > 1 else '')} session, which is "
                                  "running: end it first to resume this there")}, 409
            slot = was
        else:
            slot = next((n for n in range(1, cap + 1) if n not in taken), 0)
            if not slot:
                return {"error": _slots_full(project, a, cap, mine, len(taken - running))}, 409
        arg = f"{a.id}:{project}" + (f":r:{conv}" if conv else "") + (f":s:{slot}" if slot > 1 else "")
        why = slot_held(project, uid, arg)
        if why:
            return {"error": why}, 409
        _SLOT_HOLDS[(uid, tmux_name(project), a.id, slot)] = (time.monotonic(), project)
    return {"slot": slot}, 200


def claude_working(project, uid, agent="", slot=1):
    """Whether that account's session of one agent on this project is
    mid-prompt, here or on a node (session_state: Claude's pane title,
    another agent's hooks), in its slot. The owner's is the bare
    name, as everywhere else on the page."""
    want = agents.session_name(agent, project, slot)
    owner = users.uid_of(users.get(users.owner_name() or ""))
    return any(tmux_base(s["name"]) == want and (tmux_owner(s["name"]) or owner) == uid
               and (s.get("claude") or {}).get("state") == "working"
               for s in tmux_sessions() + node_tmux_sessions())


def sessions_anywhere():
    """Every Claude session's page name, here and on the nodes: what the
    notebook's Send to Claude has to choose from. Since sessions moved onto
    nodes (roadmap #24) the local half is the harness's and the node half
    is everybody's, and a list of only the first told every project it had
    no session while its own row showed one."""
    return [s["name"] for s in tmux_sessions()] + [s["name"] for s in node_tmux_sessions()]


def session_tokens_for(nid, sessions):
    """[{project, uid, token}] for the Claude sessions alive on one node.

    A session's token slides forward on every answer it gets, so one that is
    working never runs out. One that sits idle past twelve hours has nothing
    to slide it, and a dead token is deliberately never renewed: that refusal
    is what makes the life mean anything for a token that leaked. So the
    machine the session is running on is told a fresh one on its heartbeat,
    and a token then lives exactly as long as its tmux session does.

    Matched from the PROJECT towards the session name, never the other way:
    tmux rewrites `.` and `:` in a name, so `ep.silon` runs as
    `claude-ep_silon` and the project cannot be read back out of it.

    A session name is the node's own word, so it earns a token only for a
    space that works on THIS node, and for an account that may work on that
    space: a node that named another space's session, or another
    person's, was handed their token, and with it that account's agent
    sign-in. What the node is told is what a terminal opened there by that
    person would have been given, never more.
    """
    want = {}
    for name in project_names(users.ALL):
        pf = prefs.get(name) or {}
        if nid not in ({pf.get("node") or ""} | set(pf.get("nodes") or [])) - {""}:
            continue
        for n in agent_sessions(name):
            want[n] = name
    names = account_names()
    out = []
    seen = set()
    for row in sessions if isinstance(sessions, list) else []:
        real = str((row or {}).get("name") or "")
        uid, base = tmux_owner(real), tmux_base(real)
        project = want.get(base)
        if not uid or not project or (uid, project) in seen:
            continue
        who = users.get(names.get(uid) or "") if names.get(uid) else None
        if not who or not users.may_work(who, project):
            continue
        # ...and only for a pair this controller opened a terminal of on
        # this node: what the node was given already.
        if not sessionsasked.asked(nid, uid, project):
            continue
        seen.add((uid, project))
        out.append({"project": project, "uid": uid,
                    "token": users.mint_session(project, uid=uid)})
        # ...and one for each other repository its project's session works
        # in, kept by the agent under that repository as this is.
        key = repos.project_of(project)
        for m in (repos.members(key) if key else []):
            if m != project and (uid, m) not in seen and users.may_work(who, m):
                seen.add((uid, m))
                out.append({"project": m, "uid": uid, "token": users.mint_session(m, uid=uid)})
    return out[:64]


def node_tmux_sessions():
    """The sessions running on nodes (roadmap #24), shaped like this
    container's own so the Sessions card, the project rows and claude_with
    read them the same way, plus `node`, the name of the machine.

    NAMED BY THIS CONTAINER'S RULE. On a node every account is prefixed,
    the owner included; here the owner's sessions are the bare names, and
    everything on the page (the row's "is my session live", the labels,
    the kill dialog) is written against that. So the owner's node sessions
    are shown bare, and `node_name` keeps what the node calls it, which is
    what a kill has to send back. Nothing on a node is unowned, so an
    unprefixed name there is not a session of anybody's and is dropped.
    """
    if NODES_DOWN:
        return []
    owner = users.uid_of(users.get(users.owner_name() or "")) if users.owner_name() else ""
    rows = []
    for nid, (nname, sess) in nodes.node_sessions().items():
        for s in sess:
            real = s.get("name") or ""
            who = tmux_owner(real)
            if not who:
                continue
            name = tmux_base(real) if who == owner else real
            row = {"name": name, "node_name": real, "node": nname, "node_id": nid,
                   "attached": bool(s.get("attached")), "cwd": s.get("cwd", ""),
                   "created": int(s.get("created") or 0)}
            agent, stem = agents.of_session(tmux_base(real))
            if agent:
                state, task = session_state(who, real, s.get("title", ""), s.get("works"))
                # What it was last asked over the title, which Claude names
                # from the first turn and keeps.
                task = projsessions.latest_task(who, stem, row["created"], agent.id,
                                                agents.slot_of(tmux_base(real))) or task
                row["claude"] = {"state": state, "task": task, "conv": AGENT_CONV.get((who, tmux_base(real)), ""),
                                 "heard": turns.heard_at(f"{who}~{tmux_base(real)}")}
            rows.append(row)
    return rows


def _image_since():
    """When this controller's image was first seen running here, from the
    ledger the entrypoint keeps (image-log.tsv), or this process's start:
    a session begun before it was briefed by the build before."""
    rev = image_stamp().get("rev") or ""
    try:
        for line in reversed((STATE / "image-log.tsv").read_text().splitlines()):
            f = line.split("\t")
            if len(f) >= 2 and rev and f[1] == rev:
                return int(datetime.datetime.fromisoformat(f[0]).timestamp())
    except (OSError, ValueError):
        pass
    return int(_STARTED)


_STARTED = time.time()
# Read once: the image changes only with a restart of this process.
_IMAGE_SINCE = {}


def session_behind(s):
    """What changed since this session started that it does not see until
    it is started again: a toolchain installed on its
    node that puts something on its PATH, and AerieOS updated, whose
    briefing a session reads once, at its start."""
    started = int(s.get("created") or 0)
    if not started:
        return []
    why = []
    tools = toolchains.landed_since(s.get("node_id") or "", started) if s.get("node_id") else []
    if tools:
        why.append(f"{', '.join(tools[:3])}{' and more' if len(tools) > 3 else ''} installed on "
                   f"{s.get('node') or 'its node'} since it started")
    if _IMAGE_SINCE.setdefault("at", _image_since()) > started:
        why.append("AerieOS updated since it started: its briefing is the older build's")
    # A repository made in its project since (Add repository): a session
    # works in the ones its project held when it started (bb-tty's works).
    added = _repos_since(s, started)
    if added:
        why.append(f"{', '.join(added[:3])}{' and more' if len(added) > 3 else ''} added to its space since it started")
    return why


def session_behind_of(project, uid, agent, slot):
    """session_behind for the session a hook speaks for: its project, its
    account, its agent and its slot."""
    want = tmux_name(project)
    for s in projsessions.SESSIONS():
        base = tmux_base(s.get("name") or "")
        ag, stem = agents.of_session(base)
        if ag and ag.id == agent and stem == want and agents.slot_of(base) == slot \
                and projsessions.OWNER(s.get("name") or "") == uid:
            return session_behind(s)
    return []


def _repos_since(s, started):
    """The repositories of a session's project made after it started, by
    their shown names (repos.made_since), its own found by its tmux name."""
    _agent, stem = agents.of_session(tmux_base(s.get("name") or ""))
    here = next((m for ms in repos.all_members().values() for m in ms if tmux_name(m) == stem), "") if stem else ""
    return repos.made_since(here, started) if here else []


def project_busy(name, verb):
    """Why a project cannot be trashed right now, or "": its own
    terminals open, since a live session holds the directory as its working
    directory and would carry on writing wherever it went, or its dev
    instance's containers up, bound to paths that would stop existing.
    Refusals rather than things to tidy away: ending either on the
    operator's behalf is a bigger decision than the one being asked for.
    Here rather than in projects.py because these are the two that see
    outside the filesystem: tmux, and the daemon."""
    # ...here and on every node, where sessions run now: the lock
    # reads both the same way.
    live = {s["name"] for s in tmux_sessions()} | {s["name"] for s in node_tmux_sessions()}
    held = sorted(s for s in live
                  if tmux_base(s) in agent_sessions(name)
                  or tmux_base(s).startswith(tmux_name(f"shell-{name}") + "-"))
    if held:
        return ("close its terminals first: " + ", ".join(held[:3])
                + (" …" if len(held) > 3 else ""))
    # No daemon, or no compose file: nothing to protect. Broad because
    # the check reads the daemon, the store and the compose file, and
    # none of those failing is a reason to keep the project; logged, so
    # a trash that went past a fault says so.
    try:
        holds = devactions.state(name).get("exists")
    except Exception as e:                          # noqa: BLE001
        print(f"[dashboard] {verb} {name}: instance check skipped: "
              f"{type(e).__name__}: {e}", flush=True)
        holds = False
    if holds:
        return "its dev instance still has containers; press Down on the Artifacts view first"
    return ""


MAINT_BAND = ('<div class="banner maint" id="maintband" role="status" hidden>Maintenance mode is on: '
              'only you can use AerieOS. It is switched off under '
              '<a href="#/controller/settings" data-maintgo>Controller settings, Maintenance</a>.</div>')
MAINTENANCE_SAID = "AerieOS is down for maintenance: only its owner can sign in until it is over."
# A held start's band: sent hidden on every page of a bare-metal
# install and shown by the poll while the start is held.
# What it holds said as it is: the agent sessions; disks, shares,
# containers and VMs set up before come up as they were set.
HELD_BAND = ('<div class="banner held" id="heldband" role="status" hidden>The start is held: no session starts until '
             '<a href="#/controller/machine" data-heldgo>Start on This controller</a>; what this machine already had set up comes up as it was. '
             '<span data-heldwhy></span></div>')
# A moved controller's band: read-only here, the new home named.
MOVED_BAND = ('<div class="banner moved" id="movedband" role="status" hidden>This controller moved to '
              '<a data-movedto href="#"></a>: what is here is read-only, for a look back. Should the new home be lost, '
              'its bundle still downloads from Controller settings and lands on a fresh install.</div>')


def kept_out(u):
    """True when maintenance mode is on and `u` is not the owner: a session's
    token counts as the account it was minted for, so the owner's own
    sessions go on working."""
    return bool(u) and bool(settings.get("maintenance_mode")) \
        and not users.is_owner(u)


def owner_session_open(project):
    """Whether the owner's Claude session is open in the project directory,
    here or on a node: every other account's wears its prefix (tmux_owner).
    What a branch switch waits for (git.in_use)."""
    mine = claude_session(project)
    return any(tmux_base(s["name"]) == mine and not tmux_owner(s["name"])
               for s in tmux_sessions() + node_tmux_sessions())


def node_heart(n):
    """(tmux names working, when that was seen) from a node's last heartbeat:
    a Claude pane whose title carries the spinner. A node that has stopped
    answering shows nothing working, since what it said last is not true any
    more."""
    rep = n.get("reported") or {}
    heart = set()
    if n.get("live"):
        for r in rep.get("sessions") or []:
            name = str((r or {}).get("name") or "")
            ag, _stem = agents.of_session(tmux_base(name))
            if not ag:
                continue
            # By its pane title where its row says so; else by what its
            # hooks said: every agent's working session counts.
            if ag.state_from == "title":
                busy = title_state(ag, str((r or {}).get("title") or ""))[0] == "working"
            else:
                busy = _hooks_state(tmux_owner(name), name, r.get("works")) == "working"
            if busy:
                heart.add(name)
    return heart, float((rep.get("sample") or {}).get("at") or 0)


def _seen_working(rows):
    """(present, working, by screen) among a heartbeat's session rows, by
    tmux name: the coding agents' sessions whose work shows somewhere other
    than in what their hooks say, those at work, and those of them read off
    their screens. That is the witness turns.watch sets against the hooks:
    the mark a program sets on its pane's title, where its row says it does,
    and for every other agent whether its screen goes on changing (the
    node's Screens). A session its node has no word on is left out."""
    present, working, screen = set(), set(), set()
    for r in rows or []:
        name = str((r or {}).get("name") or "")
        ag, _stem = agents.of_session(tmux_base(name))
        if not ag:
            continue
        if ag.state_from == "title":
            busy = title_state(ag, str((r or {}).get("title") or ""))[0] == "working"
        elif isinstance(r.get("works"), bool):
            busy = r["works"]
            screen.add(name)
        else:
            continue
        present.add(name)
        if busy:
            working.add(name)
    return present, working, screen


# How long a turn whose end was never said is taken to go on: past it, hooks
# that went quiet in the middle of one are not covered by its beginning.
TURN_LONGEST_S = 2 * 3600


def _in_turn(name):
    """Whether the hooks of the session called this on its node last said that
    a turn began."""
    said = AGENT_STATE.get((tmux_owner(name), tmux_base(name))) or {}
    return said.get("state") == "working" and time.time() - said["at"] < TURN_LONGEST_S


def guards_watch(nid, rows):
    """A node's heartbeat, for the guard that went quiet (turns.watch)."""
    present, working, screen = _seen_working(rows)
    turns.watch(nid, present, working, unsure=screen, inside={k for k in screen if _in_turn(k)})


def guards_heard(project, uid, agent, slot):
    """A hook of that session spoke: by its tmux name on a node, which is
    what the heartbeat calls it (turn_scope's key)."""
    turns.heard(f"{uid}~{agents.session_name(agent, project, slot)}")


def _unguarded_rows(who):
    """The bell's rows for the sessions working with no word from their hooks
    (turns.unguarded), for the session's own account or an
    administrator: keyed by the stretch it was seen in, so Dismiss puts away
    this one and not the next."""
    marks = turns.unguarded()
    if not marks:
        return []
    me, admin = users.uid_of(who), users.may(who, "admin") == ""
    names = {u["uid"]: u["name"] for u in users.all_users()}
    out = []
    for nid, key, since in marks:
        uid = tmux_owner(key)
        if not admin and uid != me:
            continue
        ag, stem = agents.of_session(tmux_base(key))
        n = nodes.node(nid) or {}
        out.append({"kind": "unguarded", "id": f"{nid}|{key}", "node": n.get("name") or nid, "node_id": nid,
                    "project": stem, "session": key, "uid": uid, "who": names.get(uid, ""),
                    "agent": ag.name if ag else "", "since": int(since),
                    "key": f"unguarded:{nid}|{key}@{int(since)}"})
    return out


# The model router, nginx and the Scanners as services of the Library:
# services.py's table says each one's entry, whether it is on a node,
# and its Install and Remove, which are its own Deploy and Remove. What sets
# nginx and the Scanners is their pages'; the router's is its card's.
import services                                                  # noqa: E402


def turn_scope(project, uid, agent="", slot=1):
    """(node id, key, limit, heart, at) for a turn of `uid`'s session on
    `project` (turns.py), or None when there is no node to count on: the
    project runs on no agent node, so nothing here is the machine a session
    works on. The key is the session's tmux name on the node, which is what
    the heartbeat reports it as."""
    if NODES_DOWN:
        return None
    nid = prefs.get(project)["node"]
    n = nodes.node(nid) if nid else None
    if not n or n["kind"] != "agent":
        return None
    heart, at = node_heart(n)
    return nid, f"{uid}~{agents.session_name(agent, project, slot)}", nodes.turn_limit(nid), heart, at


def node_turns(n):
    """What a node's row says about its sessions' turns: how many are working
    and waiting now, and the limit."""
    st = turns.state(n["id"], *node_heart(n))
    return {"working": len(st["working"]), "waiting": st["waiting"],
            "limit": nodes.turn_limit(n["id"])}


def newest_transcript(project_dir, uid=""):
    """The most recent Claude transcript on a working directory, as its file,
    or None: the asking ACCOUNT's own (its ~/.claude/projects on the share,
    transcripts.dirs), and the container account's where nobody is asking.
    Read as the container account's for everybody, a new user's
    Claude button offered the owner's conversation from five days before,
    which bb-tty then could not find under that user's home."""
    if uid:
        dirs = transcripts.dirs(uid, Path(str(project_dir)).name)
    else:
        dirs = [CLAUDE_PROJECTS / str(project_dir).replace("/", "-")]
    files = []
    for d in dirs:
        try:
            files += [(f.stat().st_mtime, f) for f in d.glob("*.jsonl") if f.is_file()]
        except OSError:
            continue
    # The newest with a turn in it: one with nothing said was offered as
    # Resume and refused by bb-tty.
    return next((f for _, f in sorted(files, key=lambda x: x[0], reverse=True) if transcripts.has_turn(f)), None)


# The newest conversations, kept per project and account while the folders
# they are read from have not changed (a conversation begun or removed moves
# its folder's time), and for half a minute at most, so a conversation still
# being written shows its time that late at worst. Read on every status
# poll, for every project: the folders' globs were most of the poll's time.
_LAST_KEEP_S = 30
_last_kept = {}


def _times(paths):
    out = []
    for d in paths:
        try:
            out.append(os.stat(d).st_mtime_ns)
        except OSError:
            out.append(0)
    return tuple(out)


def _last_cached(kind, project_dir, uid, folders, read):
    """read(), kept while the account's transcripts folder and the folders
    under it that existed at the last read keep their times: a folder made
    moves the first, a conversation begun or removed moves its own. The
    candidates are a hundred or so per space (every agent and slot), on the
    projects share, and statting each on every poll was the cost itself.

    A kept answer past its half minute whose folders have not moved is
    still answered, and read again behind the poll (_last_refresh): read in
    the poll, every space's at once, it was ten of a status read's fifteen
    seconds on a slow share, every half minute. So a conversation being
    written shows its time a poll later than it did."""
    key = (kind, str(project_dir), uid)
    now = time.monotonic()
    got = _last_kept.get(key)
    if got:
        with timing.timed("last:kept"):
            same = _times(got[3]) == got[0]
        if same:
            if now - got[1] >= _LAST_KEEP_S:
                _last_refresh(key, folders, read)
            return got[2]
    return _last_read(key, folders, read)


def _last_read(key, folders, read):
    now = time.monotonic()
    with timing.timed("last:watch"):
        folders = {Path(f) for f in folders}
        cands = folders | {f.parent for f in folders}
        tops = {c.parent for c in cands} - cands
        watch = sorted({str(t) for t in tops} | {str(c) for c in cands if c.is_dir()})
        seen = _times(watch)
    with timing.timed("last:read"):
        value = read()
    if len(_last_kept) > 4096:
        _last_kept.clear()
    _last_kept[key] = (seen, now, value, watch)
    return value


# The kept answers being read again, one at a time on one thread that ends
# when there are none: a status poll asks for every space's in a row.
_last_due = {}
_last_lock = threading.Lock()
_last_worker = [None]


def _last_refresh(key, folders, read):
    with _last_lock:
        if key in _last_due:
            return
        _last_due[key] = (list(folders), read)
        if _last_worker[0] is None:
            _last_worker[0] = threading.Thread(target=_last_work, name="last-read", daemon=True)
            _last_worker[0].start()


def _last_work():
    while True:
        with _last_lock:
            key = next(iter(_last_due), None)
            if key is None:
                _last_worker[0] = None
                return
            folders, read = _last_due[key]
        # A read that fails leaves the kept answer; the next poll asks again.
        with contextlib.suppress(Exception):
            _last_read(key, folders, read)
        with _last_lock:
            _last_due.pop(key, None)


def last_claude(project_dir, uid=""):
    """The most recent Claude transcript for a working directory, or None.

    Used to offer "resume" rather than silently starting a fresh conversation
    in a project that already had one: a session's tmux dies with the machine
    it ran on, but the transcript does not: every account's ~/.claude/projects
    is a link onto the projects share (lib/common.sh's claude_projects_link),
    so this reads what a session on a node wrote.
    """
    with timing.timed("last:dirs"):
        folders = transcripts.dirs(uid, Path(str(project_dir)).name) if uid else [CLAUDE_PROJECTS / str(project_dir).replace("/", "-")]

    def read():
        newest = newest_transcript(project_dir, uid)
        if newest is None:
            return None
        try:
            return {"id": newest.stem, "when": int(newest.stat().st_mtime)}
        except OSError:
            return None
    got = _last_cached("first", project_dir, uid, folders, read)
    return dict(got) if got else None


def last_agents(project_dir, uid=""):
    """{agent id: {id, when}}: the newest conversation of each coding agent
    beside Claude on this project, the account's own, from the <agent>/
    folder its Stop hook copies a session's log into (transcripts.py)."""
    if not uid:
        return {}
    with timing.timed("last:dirs"):
        roots = transcripts.dirs(uid, Path(str(project_dir)).name)
    with timing.timed("last:others"):
        others = transcripts.others()

    def read():
        out = {}
        for d in roots:
            for a in others:
                try:
                    files = [f for f in (d / a).glob("*.jsonl") if f.is_file()]
                except OSError:
                    continue
                for f in files:
                    try:
                        when = int(f.stat().st_mtime)
                    except OSError:
                        continue
                    if when > (out.get(a) or {}).get("when", 0):
                        out[a] = {"id": f.stem, "when": when}
        return out
    folders = [d / a for d in roots for a in others]
    return {k: dict(v) for k, v in _last_cached("agents", project_dir, uid, folders, read).items()}


def last_every(project_dir, uid=""):
    """{agent id: {id, when}} for every coding agent: each one's newest
    conversation on this project (last_agents), and the first agent's from
    its own folder beside them, so the page reads one map for all."""
    out = last_agents(project_dir, uid)
    first = last_claude(project_dir, uid)
    if first:
        out[agents.default_id()] = first
    return out


MODEL_FAMILY = re.compile(r'"model"\s*:\s*"claude-(opus|sonnet|haiku|fable)')


def claude_model_now(project_dir, uid=""):
    """The model family the newest transcript here last answered on, or "".

    Read from the tail of the file when a project's settings dialog opens,
    so with no model set the dialog can say what Claude's default actually
    is rather than "leave as is". The tail, because a transcript runs to
    megabytes and the answer is in its last line.
    """
    f = newest_transcript(project_dir, uid)
    if f is None:
        return ""
    try:
        with open(f, "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 131072))
            tail = fh.read().decode("utf-8", "replace")
    except OSError:
        return ""
    found = MODEL_FAMILY.findall(tail)
    return found[-1] if found else ""


def end_agents(project):
    """End this project's coding-agent sessions, every agent's
    (Claude's alone was ended, and a ChatGPT or Copilot session kept what it
    started with), so the next Start agent starts one on the setting just
    saved. {ended, on_node?} if any was, else {ended: False, why}."""
    out = {"ended": False, "why": "no session is running here"}
    # Every slot's name is asked of the lists once, not each of the lists
    # once a name (nine slots of each agent).
    live = {s["name"] for s in tmux_sessions()} | {x["name"] for x in node_tmux_sessions()}
    for session in agent_sessions(project):
        if session not in live:
            continue
        r = _end_agent(session)
        if r.get("ended"):
            out = r
        elif not out.get("ended") and r.get("why") != "no session is running here":
            out = r
    return out


def _end_agent(session):
    """End one agent's session on a project, so the next press starts one
    on the setting just saved.

    It used to RESPAWN the pane in place, with `tmux respawn-pane -k` running
    the launcher again with `--respawn`, which kept the session, and the browser
    tab attached to it, and meant the change landed somewhere nobody was
    looking. The operator's call: end it, and let the button start it
    again. Simpler to say and simpler to trust, and it asks nothing of a
    node's agent that killing a session from the Sessions card has not asked
    for months, so the version gate that came with the respawn op is gone
    with it.

    A session ended is not a conversation lost: the transcript is the
    account's own and Start agent resumes it. What it costs is the turn in
    flight, which is what the dialog asking about it says.
    """
    if session not in {s["name"] for s in tmux_sessions()}:
        # On a node, through its agent, under the name that machine knows it
        # by, which is the same path the Sessions card's kill takes.
        on_node = next((x for x in node_tmux_sessions()
                        if x["name"] == session), None)
        if not on_node:
            return {"ended": False, "why": "no session is running here"}
        r = nodes.session_kill(on_node["node_id"], on_node["node_name"])
        if r.get("error"):
            return {"ended": False, "why": r["error"]}
        cut_tokens_of(session, on_node["node_id"])
        return {"ended": True, "on_node": on_node["node"]}
    r = run(["tmux", "kill-session", "-t", "=" + session], timeout=10)
    tmux_forget()
    if r["code"] != 0:
        return {"ended": False, "why": (r["out"] or "tmux refused").strip()[:200]}
    cut_tokens_of(session, "")
    return {"ended": True}


def end_session(session, node="", wait=False):
    """End one session by its page name, wherever it runs: on a node through
    its agent's held poll, by node id when the caller knows it (one name can
    live here and there), else with this container's tmux. A name that is
    not a live session is already ended and answers {gone} rather than an
    error, because the caller that wants a clean slate (Sign in ending the
    sign-in terminal first) asks for exactly that ordinary case. The
    Sessions card's kill (_session) and an administrator's End in a
    project's settings (projsessions.py) are this one path. With `wait`
    (a Restart, whose new session would attach to the one going down), a
    node's answers once the node says it has ended, `gone` saying whether
    it did; this container's tmux ends it before answering anyway. A node
    the caller names is held to the session's own: one that is no node's id
    is refused, and a session of that name running somewhere else is said
    to, never ended in its place nor answered as gone."""
    named = {}
    if node and not NODES_DOWN:
        named = nodes.node(node)
        if not named:
            return {"error": f"no node has the id {node}"}
        if named.get("kind") == "local":
            node = ""
    here = {s["name"] for s in tmux_sessions()}
    there = [s for s in node_tmux_sessions() if s["name"] == session]
    on_node = next((s for s in there if not node or s["node_id"] == node), None)
    if node and not on_node and (there or session in here):
        return {"error": f"{session} runs somewhere else, not on {named.get('name') or node}"}
    if on_node and (node or session not in here):
        if wait:
            r = nodes.session_kill_wait(on_node["node_id"], on_node["node_name"])
        else:
            r = nodes.session_kill(on_node["node_id"], on_node["node_name"])
        if not r.get("error"):
            cut_tokens_of(session, on_node["node_id"])
            agent_conv_drop(session)
        return r
    if session not in here:
        agent_conv_drop(session)
        return {"code": 0, "out": "", "err": "", "gone": True}
    # By its exact name: a bare target also matches the sessions the name
    # begins, another space's among them.
    r = run(["tmux", "kill-session", "-t", "=" + session], timeout=10)
    tmux_forget()
    if r["code"] == 0:
        cut_tokens_of(session, "")
        agent_conv_drop(session)
    return r


def session_space(name):
    """The space a session's name says it is on (an agent's session in any
    slot, or a terminal's shell), or "": the name tmux knows it by back to
    the space's own."""
    base = tmux_base(name)
    ag, stem = agents.of_session(base)
    if not ag:
        m = re.match(r"shell-(.+)-\d+$", base)
        stem = m.group(1) if m else ""
    if not stem:
        return ""
    return next((p for p in project_names(users.ALL) if tmux_name(p) == stem or p == stem), "")


def cut_tokens_of(session, node_id):
    """An ended session's token ends with it. A token is an account's on a
    space, and one file holds it for every session of that account there
    (each slot, each shell, and each repository of the space), so it is cut
    when the session ended was the account's last on that space, here and
    on every node, and left for the ones still running otherwise."""
    # A bare name is the owner's (their sessions carry no account in front),
    # and their token is cut as anybody's is.
    whose = lambda name: tmux_owner(name) or users.owner_uid()      # noqa: E731
    uid, project = whose(session), session_space(session)
    if not uid or not project:
        return
    key = repos.project_of(project)
    members = set(repos.members(key) if key else []) | {project}
    for s in tmux_sessions() + node_tmux_sessions():
        if s["name"] == session and (s.get("node_id") or "") == node_id:
            continue                    # the one ended, where a listing still holds it
        if whose(s["name"]) == uid and session_space(s["name"]) in members:
            return
    users.cut_session_tokens([(m, uid) for m in sorted(members)])


def others_sessions():
    """Every session and terminal open that is not the owner's, here and on
    the nodes, as maintenance mode's question lists them:
    whose, which project, which agent or a shell, what it is doing,
    and where. What turning maintenance on ends."""
    owner = users.get(users.owner_name() or "") or {}
    mine = owner.get("uid") or ""
    names = account_names()
    out = []
    for s in tmux_sessions() + node_tmux_sessions():
        uid = tmux_owner(s["name"])
        if not uid or uid == mine:
            continue
        base = tmux_base(s["name"])
        ag, stem = agents.of_session(base)
        if not ag:
            # A terminal's project is in its name: shell-PROJECT-N.
            m = re.match(r"shell-(.+)-\d+$", base)
            stem = m.group(1) if m and registry.is_project(m.group(1)) else ""
        st = (s.get("claude") or {}).get("state") or ""
        out.append({"name": s["name"], "node_id": s.get("node_id") or "", "who": names.get(uid) or uid,
                    "project": registry.label(stem) if stem else "",
                    "what": ag.name if ag else "a terminal",
                    "state": st if ag else "open", "node": s.get("node") or "this controller"})
    return out


def end_others_sessions(rows):
    """Maintenance on: each of those ended, in the background, since a node
    answers through its held poll."""
    def go():
        for r in rows:
            try:
                end_session(r["name"], r["node_id"])
            except Exception as e:                                  # noqa: BLE001
                print(f"dashboard: maintenance could not end {r['name']}: {e}", flush=True)
    threading.Thread(target=go, daemon=True).start()


def uptime():
    # PID 1 started when the container did, so its elapsed time is the
    # container's; /proc/uptime alone is the host's under a shared kernel.
    # Read from /proc in ps's own etime shape ([[dd-]hh:]mm:ss) rather than
    # forking ps on every status poll; ps where /proc does not say.
    try:
        start = int(open("/proc/1/stat").read().rsplit(")", 1)[1].split()[19])
        up = float(open("/proc/uptime").read().split()[0])
        secs = max(0, int(up - start / os.sysconf("SC_CLK_TCK")))
        d, rest = divmod(secs, 86400)
        h, rest = divmod(rest, 3600)
        m, sec = divmod(rest, 60)
        return (f"{d}-{h:02d}:{m:02d}:{sec:02d}" if d else f"{h:02d}:{m:02d}:{sec:02d}" if h
                else f"{m:02d}:{sec:02d}")
    except (OSError, ValueError, IndexError):
        r = run(["ps", "-o", "etime=", "-p", "1"], timeout=10)
        return r["out"].strip() or "?"


# The API surface the companion app is written against (apps/android/). One
# number, moved with the app: apps/android/api-surface.json names every path
# and field the app reads and carries the same number, test/appapi.mjs
# holds the running server to that file, and the app compares this against
# its own TARGET_API to say when it is behind. A change to a path or a
# field listed there bumps all three together: the app, the file, this; a
# field is removed only in the release after a released app stopped
# reading it, with a changelog line.
APP_API = 10
# The oldest app API this controller still answers: the one the app of the
# oldest release an install updates from speaks. The app says its own in
# its User-Agent (AerieOS-app/VERSION api/N), and one from before this is
# refused in a sentence on every route but /api/meta, which is how it
# learns where the newer app is. It moves with the removal of a field an
# older app read, never before the release after the app stopped reading it.
APP_API_MIN = 9
APP_SAID = re.compile(r"AerieOS-app/\S+ api/(\d+)")


def app_api_refused(agent):
    """Why the phone app that says `agent` (its User-Agent) is refused, or
    "": nothing for a client that is not the app."""
    m = APP_SAID.search(str(agent or ""))
    if not m or int(m.group(1)) >= APP_API_MIN:
        return ""
    return (f"this AerieOS app speaks API {int(m.group(1))} and the controller needs {APP_API_MIN} or newer: "
            "update the app from its card on the controller's Library")
# How long the app's live connection is held before an empty answer:
# under the app's 60 s read timeout, and long enough to cost little.
PHONE_WAIT_S = 45


# AerieOS's own repository, as a project's origin names it over https or ssh:
# the table's repository, or the slug or first name it had (the git host
# sends an old address on).
_SELF_OWNER, _, _SELF_NAME = product.REPOSITORY.partition("/")
SELF_REPO = re.compile(r"github\.com[:/]" + re.escape((_SELF_OWNER or product.MAKER).lower()) + r"/(?:"
                       + "|".join(re.escape(s) for s in dict.fromkeys((_SELF_NAME, product.SLUG, product.ORIGIN)) if s)
                       + r")(?:\.git)?/?$", re.I)


def self_dist():
    """dist/ of the project whose origin is AerieOS's own repository, or
    None. Found by the remote and not by the folder, since a project
    renamed on the dashboard keeps its folder. Each project's .git/config is
    read rather than git asked, since the app asks /api/meta on every start."""
    try:
        dirs = sorted(p for p in WORKSPACE.iterdir() if p.is_dir())
    except OSError:
        return None
    for p in dirs:
        try:
            conf = (p / ".git" / "config").read_text(errors="replace")
        except OSError:
            continue
        m = re.search(r'^\[remote "origin"\][^\[]*?^\s*url\s*=\s*(\S+)', conf, re.M)
        if m and SELF_REPO.search(m.group(1)):
            return p / "dist"
    return None


def app_apk():
    """The newest companion APK in AerieOS's own dist/, if this
    controller has the repository as a project: what the app points at when
    it finds itself behind. Its filename only; the Artifacts view serves it."""
    d = self_dist()
    if d is None:
        return ""
    try:
        apks = sorted((p for p in d.iterdir() if p.suffix == ".apk" and p.is_file()),
                      key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return ""
    # A signed build first: the app on a phone was installed signed, and
    # Android will not update it with anything signed otherwise. The newest
    # file was offered whatever it was, and on 5 Oct that was a debug build
    # of uncommitted changes, which the operator's phone refused.
    # Without a signed one, a build of a commit; a dirty one never.
    pick = ([p for p in apks if "-signed" in p.name]
            or [p for p in apks if "-dirty" not in p.name and "dirty" not in p.stem.split("-")[-1]])
    return pick[0].name if pick else ""


def app_apk_sha():
    """The newest companion APK's sha256, for the app to check a download
    against before it installs; "" when there is none."""
    name = app_apk()
    d = self_dist()
    if not name or d is None:
        return ""
    try:
        h = hashlib.sha256()
        with open(d / name, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


# The page's own scripts, each named with its version as the page is served.
# `no-cache` makes a browser ask before it uses a copy, but a phone left on
# the page across an update still met the old Global rules dialog after it
# reloaded, and a URL that changes with the file cannot be answered from a
# copy of the file before it. The version is the script's size and mtime,
# the same thing its ETag is; the page's own tag covers them all, so a change
# to one script alone is still a new page.
_SCRIPT_TAG = re.compile(rb'<script src="((?:tab|nb|page)-[a-z-]+\.js)">')
# ...and its stylesheet, a file a layer, named and versioned the
# same way.
_STYLE_TAG = re.compile(rb'<link rel="stylesheet" href="(page-[a-z-]+\.css)">')
_page_scripts = {"mtime": None, "names": frozenset(), "styles": frozenset()}


def _page_files():
    p = HERE / "index.html"
    try:
        m = p.stat().st_mtime_ns
    except OSError:
        return _page_scripts
    if _page_scripts["mtime"] != m:
        raw = p.read_bytes()
        _page_scripts.update(mtime=m, names=frozenset(n.decode() for n in _SCRIPT_TAG.findall(raw)),
                             styles=frozenset(n.decode() for n in _STYLE_TAG.findall(raw)))
    return _page_scripts


def page_scripts():
    """The companion scripts index.html loads, by name: the allow-list the
    server serves them from, read off the page's own script tags so a new
    file is added in one place, the page, and nothing else is served. Read
    again when index.html changes. The page-*.js files were missing from the
    versioning pattern above until this read it the same way."""
    return _page_files()["names"]


def page_styles():
    """The stylesheets index.html links, by name, read off its own link
    tags as the scripts are."""
    return _page_files()["styles"]


_sri = {}
# What _static last sent of each file, by (file, compressed or not).
_static_kept = {}


def _integrity_of(name, version):
    """csp.integrity of a page script as it is served (leanpage), kept by
    its version."""
    key = (name, version)
    if key not in _sri:
        try:
            _sri[key] = csp.integrity(leanpage.served(HERE / name))
        except OSError:
            return ""
        if len(_sri) > 512:
            _sri.clear()
            _sri[key] = csp.integrity(leanpage.served(HERE / name))
    return _sri[key]


def _lean(rel):
    """Whether a file is the page's own and is served without its comments
    (leanpage): the page, its scripts and its stylesheets.
    Not a vendor's file, whose comments carry its license."""
    return rel == "index.html" or rel in page_scripts() or rel in page_styles()


def _versioned_page(raw, tag):
    parts = [tag]

    def named(m):
        try:
            st = (HERE / m.group(1).decode()).stat()
        except OSError:
            return m.group(0)
        v = f"{st.st_size:x}-{st.st_mtime_ns:x}"
        parts.append(v)
        # Subresource Integrity: the file's own digest, so a
        # script that arrives changed is not run.
        return (b'<script src="' + m.group(1) + b"?v=" + v.encode() + b'" integrity="'
                + _integrity_of(m.group(1).decode(), v).encode() + b'">')
    out = _SCRIPT_TAG.sub(named, raw)

    def styled(m):
        try:
            st = (HERE / m.group(1).decode()).stat()
        except OSError:
            return m.group(0)
        v = f"{st.st_size:x}-{st.st_mtime_ns:x}"
        parts.append(v)
        return (b'<link rel="stylesheet" href="' + m.group(1) + b"?v=" + v.encode() + b'" integrity="'
                + _integrity_of(m.group(1).decode(), v).encode() + b'">')
    out = _STYLE_TAG.sub(styled, out)
    # The install's banner, at its place under the header; part of the
    # page's tag, so a banner changed at a restart is not served from a copy.
    # ...and maintenance mode's, shown to the owner by the page while it is on,
    # and sent showing while it is on, so it is there at the first paint and
    # not only once the first status read lands: with
    # it on, the owner is the one account the page is for.
    band = featuresoff.banner_html() + (MAINT_BAND.replace(' hidden>', '>', 1)
                                        if settings.get("maintenance_mode") else MAINT_BAND) \
        + (HELD_BAND.replace(' hidden>', '>', 1) if held.is_held() else HELD_BAND) \
        + (MOVED_BAND.replace(' hidden>', '>', 1) if move.moved_to() else MOVED_BAND)
    out = out.replace(b"<!--BANNER-->", band.encode())
    parts.append(hashlib.sha256(band.encode()).hexdigest()[:8])
    # The coding agents a session may run, as data the page's scripts read
    # as they load (page-agents.js): the page names no agent itself, and its
    # first draw, before any status read, knows them all. Part of the tag,
    # so a pack that brings an agent is not met by a kept page without it.
    table = json.dumps(agents.page_table(), separators=(",", ":")).replace("<", "\\u003c").encode()
    out = out.replace(b"<!--AGENTS-->", b'<script type="application/json" id="agentsTable">' + table + b"</script>")
    parts.append(hashlib.sha256(table).hexdigest()[:8])
    # Every script runs as written, in order: Cloudflare's Rocket Loader
    # defers the ones that do not say so, and the page then met its own
    # names before they were defined (a ReferenceError).
    out = out.replace(b"<script", b'<script data-cfasync="false"')
    return out, 'W/"' + hashlib.sha256("|".join(parts).encode()).hexdigest()[:24] + '"'


# ---- the request trace -----------------------------------------
# Every request this server answered, lately: when, the method, the path with
# its query keys, and who (a person, a session, an agent, the companion app)
# by the user agent and the principal the handler proved. A ring, in memory,
# because the question it answers is "what is the page asking for right
# now": the adb probe that put a row a minute on the Jobs tab and the tab
# that asked for its listing three times were both visible in one such
# window and invisible everywhere else. /api/trace reads it; `aerie dashboard
# trace` prints it. Nothing here is persisted.
_TRACE = collections.deque(maxlen=6000)
_trace_lock = threading.Lock()


# The process's CPU clock beside the wall clock, a sample a request: over a
# window, how much of one core the server spent, which tells a server short
# of CPU (every request slow, each mostly waiting) from one slow request.
_CPU = collections.deque(maxlen=6000)


def trace_note(handler, ms=0, cpu=0, parts=None):
    # A note beside the request, never a fault in it: whatever goes wrong
    # here is swallowed, since the answer has already been sent. Broad
    # because it runs on every request and must never become one's 500;
    # the first fault is logged, the rest would only say it again.
    try:
        path, _, query = handler.path.partition("?")
        keys = "&".join(sorted(k for k in urllib.parse.parse_qs(query, keep_blank_values=True)))
        # ...and what a handler chose to add (the devapp action): a
        # POST keyed by its path alone could not say which verb was slow.
        extra = getattr(handler, "trace_extra", "")
        if extra:
            keys = f"{keys}&{extra}" if keys else extra
        ua = (handler.headers.get("User-Agent") or "")[:40]
        who = getattr(_writing, "who", None) or {}
        by = ("session" if who.get("session") else "agent" if path.startswith("/api/v1/agent")
              else "user" if who.get("name") else "anon")
        with _trace_lock:
            _TRACE.append((time.time(), handler.command, path, keys, by, ua, int(ms), int(cpu), parts or {}))
            _CPU.append((time.time(), time.process_time()))
    except Exception as e:                                  # noqa: BLE001
        if not _trace_said:
            _trace_said.append(True)
            print(f"[dashboard] trace: {type(e).__name__}: {e} (said once)", flush=True)


_trace_said = []


def sync_trace(req):
    """What the trace says beside a node's sync call: its action and the
    tree it is for, each only where it is a plain word."""
    return "&".join(f"{k}={v}" for k, v in (("action", req.get("action")), ("project", req.get("project")))
                    if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9._/-]{1,80}", v))


def trace_since(since):
    now = time.time()
    with _trace_lock:
        rows = [r for r in _TRACE if r[0] >= since]
    groups = {}
    slow = []
    sections = {}
    for t, method, path, keys, by, ua, ms, cpu, parts in rows:
        agent = ("app" if "AerieOS" in ua else "curl" if ua.startswith("curl")
                 else "browser" if "Mozilla" in ua else (ua.split("/")[0] or "?"))
        key = (method, path + ("?" + keys if keys else ""), by, agent)
        g = groups.setdefault(key, {"n": 0, "first": t, "last": t, "ms_max": 0, "ms_sum": 0, "cpu_sum": 0})
        g["cpu_sum"] += cpu
        # Where it went (timing.py): each named part's total across the window.
        for name, pm in parts.items():
            sc = sections.setdefault(name, {"n": 0, "sum": 0, "max": 0})
            sc["n"] += 1
            sc["sum"] += pm
            sc["max"] = max(sc["max"], pm)
        g["n"] += 1
        g["first"] = min(g["first"], t)
        g["last"] = max(g["last"], t)
        # How long each took: a tab that loads slowly is one request
        # that took seconds, and a count alone cannot say which.
        g["ms_max"] = max(g["ms_max"], ms)
        g["ms_sum"] += ms
        slow.append((ms, t, method, key[1], by, agent, cpu, parts))
    out = [{"method": k[0], "path": k[1], "by": k[2], "agent": k[3], "n": v["n"],
            "first": v["first"], "last": v["last"], "ms_max": v["ms_max"],
            "ms_avg": v["ms_sum"] // max(1, v["n"]), "cpu_avg": v["cpu_sum"] // max(1, v["n"])}
           for k, v in groups.items()]
    out.sort(key=lambda r: -r["n"])
    # A long poll is slow by design (it waits to be told): not a slow answer.
    slow = [r for r in slow if not r[3].startswith(("/api/phone/wait", "/api/v1/agent/work"))]
    slow.sort(key=lambda r: -r[0])
    with _trace_lock:
        cpus = [c for c in _CPU if c[0] >= since]
    busy = (round((cpus[-1][1] - cpus[0][1]) / (cpus[-1][0] - cpus[0][0]), 2)
            if len(cpus) > 1 and cpus[-1][0] > cpus[0][0] else None)
    return {"since": since, "now": now, "total": len(rows), "rows": out,
            # How much of one core the server spent over the window, and its
            # threads now: near 1.0 is a server short of CPU (Python runs one
            # thread at a time), whatever page is asked for.
            "busy": busy, "threads": threading.active_count(),
            "sections": sorted(({"name": k, "n": v["n"], "avg": v["sum"] // max(1, v["n"]), "max": v["max"],
                                 "sum": v["sum"]} for k, v in sections.items()), key=lambda r: -r["sum"])[:30],
            "slow": [{"ms": r[0], "at": r[1], "method": r[2], "path": r[3], "by": r[4], "agent": r[5],
                      "cpu": r[6], "parts": dict(sorted(r[7].items(), key=lambda x: -x[1])[:4])}
                     for r in slow[:8] if r[0] >= 500]}


# ---- a session told the controller moved -----------------------------
# A session keeps the briefing it was handed at its start, and nothing
# re-briefs it when the controller is rebuilt within a compatibility window.
# So the build a session began on is kept, per session, and on its next
# prompt after a rebuild the hook's line says the controller moved and where
# to read what changed: once per build, since the file then carries the new
# one. Persisted, because the rebuild that this is about restarts this
# process. Node sessions only: the hook posts from a node, and a session
# runs on one.
SESSION_SEEN = "session-seen.json"
# What the operator can change on a project that a session should be told of
# on its next prompt, with the verb that reads it. The
# roadmap is roadmap.catchup's, which says which item moved; these say the
# half. A session's own writes through the API are marked seen as they land
# (session_mark_own), so only somebody else's move is said.
SEEN_HALVES = (("bug", "bugs", "`aerie bug`"), ("rules", "rules", "`aerie rules`"),
               ("mem", "memories", "the notebook's Memory view"),
               ("prefs", "settings", "`aerie settings`"),
               # ...and the design, which the house rules' fingerprint does
               # not cover: a session styling a page went on with the
               # old one, and docs/design-language.md was never written again.
               ("design", "design", "`aerie design show`, and write docs/design-language.md again with "
                                    "`aerie design file` before committing it"),
               # ...and the wiki: a person's page saved or pulled reached no
               # session, which went on with the page as it last read it.
               ("wiki", "wiki", "`aerie wiki`"))
_seen_lock = threading.Lock()


def _build_now():
    st = image_stamp()
    return st.get("version") or st.get("rev") or ""


def _seen_load():
    path = STATE / SESSION_SEEN
    try:
        d = json.loads(path.read_text())
    except (OSError, ValueError):
        d = {}
    return d if isinstance(d, dict) else {}


def _seen_now(project, who):
    """The tokens a session is compared against: the poll's per-project
    revisions, a digest of the project's own settings (the poll's prefs
    token is one mtime for every project), and the count of memory edits
    made through the notebook by somebody who is not a session. Not the
    memory files' mtimes, which the poll's token is: a session's own memory
    tool writes those files without passing through here, and read as
    news to the session that wrote them. The two store tokens are
    read as the poll reads them, and not by asking the whole poll for them:
    every relayed verb and prompt hook asked."""
    r = {}
    if WORKSPACE.joinpath(project).is_dir() and not project.startswith(".") \
            and (who is None or who is users.ALL or users.may_see(who, project)):
        r = {f"bug:{project}": _cached(STATE / "bugs.json", bugs.revisions).get(project, 0),
             f"rules:{project}": _cached(STATE / "rules.json", rules.revisions).get(project, rules.EMPTY_REV)}
    try:
        pf = json.dumps(prefs.get(project) or {}, sort_keys=True)
    except Exception:                                                     # noqa: BLE001
        pf = ""
    edits = _seen_load().get("_mem_edits")
    edits = edits if isinstance(edits, dict) else {}
    try:
        dz = json.dumps(design.saved(project) or {}, sort_keys=True)
    except Exception:                                                     # noqa: BLE001
        dz = ""
    return {"bug": str(r.get(f"bug:{project}") or ""), "rules": str(r.get(f"rules:{project}") or ""),
            "mem": str(edits.get(project) or 0),
            "prefs": hashlib.sha256(pf.encode()).hexdigest()[:12] if pf else "",
            "design": hashlib.sha256(dz.encode()).hexdigest()[:12] if dz not in ("", "{}") else "",
            "wiki": _wiki_rev(project)}


def _wiki_rev(project):
    """The wiki's revision for the seen tokens, "" where it has none or it
    cannot be read: a token that failed to read must not read as a change."""
    try:
        return str(wiki.rev(project) or "")
    except Exception:                                                     # noqa: BLE001
        return ""


def _memory_written(req, held):
    """Whether a POST to /api/memory wrote a memory: one of memory.verb's
    writes, answered without an error. A history read writes nothing, and
    counting it told a project's sessions its memories had changed when a
    person had only read the log; a refusal or a conflict writes
    nothing either. `held` is the reply _post is holding."""
    if field(req, "action") not in memory.WRITES or not held:
        return False
    obj, code, _cookie = held[-1]
    return code == 200 and isinstance(obj, dict) and not obj.get("error")


def _mem_edited(project):
    """One more memory edit on this project through the notebook, by
    somebody who is not a session: the seen note's memory half."""
    if not project:
        return
    try:
        with _seen_lock:
            d = _seen_load()
            edits = d.get("_mem_edits") if isinstance(d.get("_mem_edits"), dict) else {}
            edits[project] = int(edits.get(project) or 0) + 1
            d["_mem_edits"] = edits
            write_json(STATE / SESSION_SEEN, d)
    except Exception as e:                                                # noqa: BLE001
        print(f"[dashboard] session seen: {type(e).__name__}: {e}", flush=True)


def session_mark_own(project, uid, who, since=None):
    """A session's own write to the notebook or the settings is seen by it
    as it lands, so its next prompt does not read it back as news. With
    `since`, the tokens as they stood before the write, only the halves
    that moved across it are marked: a bb verb relayed from a node may be
    a read, and a read must not mark what somebody else changed as seen."""
    if not project or not uid:
        return
    try:
        now = _seen_now(project, who)
        if since is not None:
            now = {k: v for k, v in now.items() if since.get(k) != v}
            if not now:
                return
        with _seen_lock:
            d = _seen_load()
            for key, rec in d.items():
                if key.startswith(f"{project}|{uid}|") and isinstance(rec, dict):
                    rec["revs"] = {**(rec.get("revs") or {}), **now}
            write_json(STATE / SESSION_SEEN, d)
    except Exception as e:                                                # noqa: BLE001
        print(f"[dashboard] session seen: {type(e).__name__}: {e}", flush=True)


# What a session is told where it asks for the controller's diagnostics, the
# trace of what it was asked, the reports or a machine's log: none of them is
# read by a session, on any install. A person downloads them and hands the
# file over, and the same verb reads the file.
DIAG_ELSEWHERE = ("a session reads no controller's diagnostics and no machine's log: a person downloads them "
                  "(Controller settings, AerieOS bug reports, Download diagnostics) and puts the file in the "
                  "space's tree, and aerie diag read FILE reads it there")


# A Reset that un-enrolls its nodes first: their uninstalls run, and the
# reset follows once each node is retired. Read by GET /api/reset.
_reset_job = {}
_reset_lock = threading.Lock()
RESET_WAIT_S = 20 * 60


def _reset_after(principal):
    """Wait for every node a Reset is un-enrolling to be retired, then reset.
    A node that has not reported in RESET_WAIT_S, or whose uninstall failed,
    stops it with the reason, and nothing is moved."""
    while True:
        rows = _reset_job.get("nodes") or []
        for x in rows:
            n = nodes.node(x["id"]) or {}
            if n.get("state") == "retired" or not n:
                x["done"] = True
            elif x.get("job"):
                j = nodes.job(x["job"], with_log=False) or {}
                if j.get("state") in ("failed", "canceled"):
                    x["error"] = f"its uninstall {j['state']}: {j.get('error') or 'no reason given'}"
        bad = [x for x in rows if x.get("error")]
        if bad or time.time() - _reset_job.get("started", 0) > RESET_WAIT_S:
            _reset_job.update(running=False, error="; ".join(f"{x['name']}: {x['error']}" for x in bad)
                              or "; ".join(f"{x['name']} has not reported its uninstall"
                                           for x in rows if not x.get("done")) + f" in {RESET_WAIT_S // 60} minutes")
            print(f"dashboard: reset stopped: {_reset_job['error']}", flush=True)
            return
        if all(x.get("done") for x in rows):
            break
        time.sleep(3)
    r, status = settings.reset(STATE)
    if status != 200:
        _reset_job.update(running=False, error=r.get("error") or "the reset failed")
        return
    _reset_job.update(running=False, moved_to=r["moved_to"])
    print(f"dashboard: {principal} reset this controller after un-enrolling "
          f"{', '.join(x['name'] for x in _reset_job['nodes'])}; the old state is in {r['moved_to']}", flush=True)
    threading.Timer(1.0, lambda: os.execv(sys.executable, sys.orig_argv)).start()


# A controller installed bare metal, by the marker its installer
# writes into the env file it starts from (AERIE_INSTALL=bare-metal,
# nodes/install-controller.sh), never by guessing from the machine: the
# container install has no such line and is what it always was.
BARE_METAL = os.environ.get("AERIE_INSTALL", "") == "bare-metal"


def setup_node():
    """The name of a node enrolled, answering and running sessions, for
    Finish on the setup page, or "": a hosting-only one holds no
    code, so a project has nowhere to work or build. On a bare-metal
    install it is this machine's own node, which the installer
    enrolled, and Finish waits for that one and not for another."""
    if nodes is None:
        return ""
    rows = nodes.node_list()
    # ...where the installer made it one (--no-node makes none, and then
    # the first run asks for a node as the container's does).
    own = BARE_METAL and any(nodes.own_machine(n) and n.get("state") != "retired" for n in rows)
    return next((n["name"] for n in rows
                 if n.get("kind") == "agent" and n.get("state") == "online" and n.get("live")
                 and not (n.get("config") or {}).get("host_only")
                 and (not own or nodes.own_machine(n))), "")
# ...and the home tunnel's, applied by tunnel.py when they change.
TUNNEL_SETTINGS = ("tunnel_host", "tunnel_token", "cf_api_token")


# The project's settings a session takes once, when it starts: the trees
# in its view (reads, sees) and the model and effort Claude was started
# with. Changed mid-session they are on the record and not in the session,
# which spent a dozen commands finding that out (report #81, 7 Oct).
START_ONLY = (("reads", "Reads"), ("sees", "Also sees"), ("model", "Model"), ("effort", "Effort"),
              ("tc_off", "Toolchains"), ("packs_on", "Tool packs"), ("works", "repositories"))


def _start_only(project):
    p = prefs.get(project) or {}
    out = {k: p.get(k) for k, _ in START_ONLY}
    # The project's repositories, which a session works in from its start
    # (bb-tty's works): one added or put back since is not in its view.
    key = repos.project_of(project)
    out["works"] = sorted(repos.members(key)) if key else []
    return out


def session_seen_note(project, uid, node, who=None, begin=False, agent="", slot=1, began=""):
    """`begin`: record the build and the notebook this session starts from.
    Each agent's session in each slot has a record of its own: one shared by
    an account's agents was renewed and used up by whichever spoke last.
    `began` is when its launcher started it, sent with its every word: a
    record of another start is an earlier session's, so this one begins here
    whether its announcement arrived or not.
    Otherwise what has moved since, in one line, and the record moved on:
    the controller's build and any half of this project's notebook or
    its settings that somebody else changed."""
    build = _build_now()
    earlier = f"{project}|{uid}|{node or ''}"
    key = f"{earlier}|{agent}|{slot}"
    try:
        revs_now = _seen_now(project, who) if who is not None else {}
        with _seen_lock:
            d = _seen_load()
            rec = d.get(key) if isinstance(d.get(key), dict) else {}
            # A session from before each had its own says no start, and goes
            # on from the record it shared.
            if not rec and not began and isinstance(d.get(earlier), dict):
                rec = d[earlier]
            if began and rec.get("began") != began:
                rec, begin = {}, True
            was_build, was_revs = str(rec.get("build") or ""), rec.get("revs") or {}
            start_now = _start_only(project)
            started = start_now if begin or not isinstance(rec.get("start"), dict) else rec["start"]
            # A key the start did not record (a session from before it was
            # one) is not news.
            stale = [label for k, label in START_ONLY if k in started and started.get(k) != start_now.get(k)]
            # Said once for each change, not on every prompt after it.
            new_stale = stale and rec.get("stale_said") != start_now
            now = {"build": build or was_build, "revs": revs_now or was_revs,
                   "start": started,
                   "stale_said": start_now if new_stale else rec.get("stale_said")}
            if began:
                now["began"] = began
            # Written when something moved, which on most prompts nothing
            # has, and as a note of the moment (not waited onto the disk).
            if now != rec:
                d[key] = now
                write_json(STATE / SESSION_SEEN, d, sync=False)
        if begin:
            return ""
        said = []
        if build and was_build and was_build != build:
            said.append(f"The controller moved to {build} since this session began (it was on {was_build}): "
                        "`aerie catchup` says what changed, and `aerie preamble` prints the briefing as "
                        "it is now; this session still holds the one it started with, so where the "
                        "change touches what you are doing, a new session is briefed with it.")
        if was_revs and revs_now:
            # A half with no revision yet (a project with no bug filed) is
            # "" and its first write is a change like any other.
            moved = [(name, verb) for k, name, verb in SEEN_HALVES
                     if k in was_revs and was_revs.get(k, "") != revs_now.get(k, "")]
            if moved:
                said.append("Since your last prompt somebody else changed this space's "
                            + ", ".join(n for n, _ in moved) + ": read "
                            + ", ".join(v for _, v in moved) + " before going on.")
        if new_stale:
            said.append(f"This space's {', '.join(stale)} changed since this session started, and "
                        "a session takes those when it starts: end it and start a new one to have "
                        "them (a space added to Reads answers aerie -p already; its tree is mounted "
                        "by the new session).")
        return " ".join(said)
    except Exception as e:                                                # noqa: BLE001
        print(f"[dashboard] session seen: {type(e).__name__}: {e}", flush=True)
        return ""


def image_stamp():
    """Which build of the image this container is running.

    Baked in at the end of the Dockerfile by CI (see AERIE_IMAGE_REV there).
    Empty when the image was built any other way, which the page reports as
    `unstamped` rather than guessing; the whole point of this is that the
    answer to "is that fix in here?" stops being an inference from uptime.

    Trimmed rather than validated: these come from the image's own build, not
    from anything a request can set, and they are only ever displayed.
    """
    return {"rev": os.environ.get("AERIE_IMAGE_REV", "").strip()[:40],
            "built": os.environ.get("AERIE_IMAGE_BUILT", "").strip()[:32],
            # The ordered name for the same build. Derived from the VERSION
            # file at build time, so an image built outside CI has none and
            # the page falls back to the commit, as it always did.
            "version": os.environ.get("AERIE_VERSION", "").strip()[:64]}


def build_id():
    """One word for the build this process serves, for a page to tell that
    the controller under it is now another: the stamp's commit, or its
    version where it carries no commit, "" for an unstamped build. A page
    reads the same off the status read's image (page-poll.js buildOf), and
    a restart of the same build leaves it as it was."""
    stamp = image_stamp()
    return stamp["rev"] or stamp["version"]


def claude_auth(home=""):
    """{"nodes": {node id: {email, plan}}}: which nodes report this account
    signed in to Claude, and as whom.

    `home` is the asking account's, because the answer is theirs: a login is
    one account's on one node, and the record of what each node reported is
    kept in that account's home (claudegrant.py). The record, and only the
    record: there is no `claude` here to ask, and asking one would answer
    about this container rather than about the machines the account's
    sessions actually run on. One small file, read when asked.
    """
    return {"nodes": {nid: {"email": v["email"], "plan": v["plan"]}
                      for nid, v in claudegrant.nodes_of(home).items()}}


def agent_auth(home=""):
    """{agent id: {"nodes": {node id: {email, plan}}}} for every coding agent
    with a sign-in of its own: what each node reported this account is
    signed in to it as, from the record kept per agent. The page reads
    every agent's here, the first's among them."""
    return {a.id: {"nodes": {nid: {"email": v["email"], "plan": v["plan"], **({"refused": True} if v.get("refused") else {})}
                             for nid, v in claudegrant.nodes_of(home, a.id).items()}}
            for a in agents.rows() if a.signs_in}


# ---- toolchains ------------------------------------------------------------
# All of it (the catalog, the probes, the sizes, the versions and the worker
# that installs) lives in toolchains.py, which is handed the two helpers it
# needs and otherwise knows nothing about this file.
import toolchains                                                  # noqa: E402

# The tool packs a person added: rows of the same catalog, kept under
# /config, and carried to the nodes in the bundle beside the shipped one.
import toolpacks                                                   # noqa: E402
import updates                                                     # noqa: E402
import catalogindex                                              # noqa: E402
import catalogmirror                                             # noqa: E402
import library                                                   # noqa: E402

import catalogrows                                               # noqa: E402
# ...and a shipped coding agent's adapter the same way: the catalog's newer
# copy in its row's place, in the table and in the bundle's catalog file.
import packformat                                                # noqa: E402
# The Android system images on each node's store, behind the Emulator tab:
# kept on the toolchain store without being toolchains (emulator.py).
import emulator                                                  # noqa: E402

# ---- reaching a running Claude session -------------------------------------
# One door, one rule about Enter, used by both the to-do list and the memory
# book. See notify.py: it presses Enter only when the line it typed visibly
# arrived, which is the one thing a permission dialog will not do.
import notify                                                    # noqa: E402


# ---- signing in ------------------------------------------------------------
# The flow runs as a job on a NODE, the machine Claude Code is installed on,
# and the card here carries its link and takes the code back. See
# signin.py for why every part of doing it in a terminal turned out to be
# somewhere it could go wrong.
import signin                                                    # noqa: E402

# ---- who may sign in --------------------------------------------------------
# The dashboard's own accounts (docs/users.md, roadmap #22). Imported here so
# that everything it needs (STATE, write_json) is already built; nothing in
# it reaches back. The FIRST account is made on the first-run screen: there
# is no environment variable behind it.
import users                                                     # noqa: E402


# Messages between accounts, and what each project's people are doing. Its own
# module for the same reason nodes and users are: the rules about who may read
# a conversation belong beside the conversation, not scattered through here.
import chat                                                     # noqa: E402

# ---- what each session is changing ------------------------------------------
# Written by the bb-work-note hook inside a session and read by `aerie work`;
# the server touches it only for a session on a node, whose hook posts the
# note here because the node has no /config to write (roadmap #24).
import overlap                                                   # noqa: E402
import plugins                                                   # noqa: E402


# ---- the test registry ------------------------------------------------------
# The notebook's sixth view: what each test protects, and what it costs. The
# timings are parsed out of a run the operator ingests; nothing here runs a
# suite, and nothing self-reports a duration.
import testreg                                                   # noqa: E402


# Which PERSON the notebook's logs should name for a change. "you" and
# "claude" answer "a person or a session" and stop there, which was the whole
# answer while there was one person; with several on a project it says
# nothing about which of them dropped an item. The audit trail on the Nodes
# tab has recorded the account since accounts existed, for exactly this
# reason, and this is the same thing for the other four logs.
#
# A thread-local rather than another argument through thirty signatures: the
# modules ask at the moment they write an event. Set on every _who(), which
# every authenticated path calls, so a handler thread reused by the next
# request cannot carry the last one's name. Resolved lazily, so the users
# file is read when something is actually written and not once per request.
_writing = threading.local()


def writer_name():
    u = getattr(_writing, "who", None)
    return str((users.account_of(u) or {}).get("name") or "") if u else ""

# ---- new project, and linking one ------------------------------------------
# Creating and cloning, and the worker that runs the ones that touch the
# network. The credential half stays here (agent_keys and the ssh aliases are
# this box's, not any one project's) and is handed over.
import forges                                                    # noqa: E402

import projects                                                  # noqa: E402
import mapping                                                   # noqa: E402

# ---- the operator's house rules ---------------------------------------------
# The one thing in the notebook a session reads and cannot write. It rides in
# front of every session started here; settings_scope() in bb-tty denies the
# file tools on the file. Roadmap #7.
import rules                                                     # noqa: E402
# The guard's reading of a shell line, from scripts/lib (rules.py put it on
# the path): `aerie rules audit` counts the account's conversations with it.
import rulehook                                                  # noqa: E402
import codebase                                                  # noqa: E402
import pending                                                   # noqa: E402
import settings                                                  # noqa: E402


# ---- who else is in the notebook --------------------------------------------
# The other half of the same question, for a browser rather than a session
# (roadmap #26). Nothing to configure: it holds live seats in memory and
# reads no state, which is the whole of its design; see its header.
import presence                                                  # noqa: E402


# ---- the bug tracker --------------------------------------------------------
# The notebook's third view. Same arrangement again: its own file, handed the
# two helpers it needs, nothing reaching back.
import bugs                                                      # noqa: E402


# The notebook's fourth view keeps a log too, and it is the odd one: nothing
# here writes findings, so the entries are derived by comparing one read of
# the report against the last.
import findings                                                  # noqa: E402


# A phone on the end of wireless adb, and pushing an extension to it. Its own
# file for the usual reason; handed the workspace because what it can push is
# derived from the projects rather than browsed for.
import phone                                                     # noqa: E402


# What a project has built, from its dist/ directory: the notebook's fifth
# view. The convention is the module's docstring; the scratch dir is where an
# .xpi is unpacked for web-ext, never dist/ itself.
import artifacts                                                 # noqa: E402
import git as gitview                                            # noqa: E402
import workspace                                                 # noqa: E402

# Each account's git worktree of a project: <this>/<project>/<uid> (common.sh
# session_dir). The Git view and the Artifacts tab both read them.
WORKTREES = Path(os.environ.get("AERIE_WORKTREES") or str(WORKSPACE / ".worktrees"))
import hardening                                                 # noqa: E402
import signing                                                   # noqa: E402
import sealtext                                                 # noqa: E402

# ...the projects' git tokens: gitcreds, and git's helper git-credential-bb...
import gitcreds                                                  # noqa: E402
# The dashboard's own TLS: the mode the settings say, the
# certificate's key sealed under the install key.
import tls                                                       # noqa: E402
# The page's Content-Security-Policy and what the browser reports against
# it (csp.py).
import csp                                                       # noqa: E402
import leanpage                                                  # noqa: E402
# Whose terminals were opened on which node: a node is handed
# a fresh session token only for a pair this controller gave it.
import sessionsasked                                             # noqa: E402
import membership                                                # noqa: E402
import roles                                                     # noqa: E402
import registry                                                  # noqa: E402
import busy                                                      # noqa: E402
# A project of several repositories: which repositories are in which,
# and prefs laying a project's settings over its repositories'.
import repos                                                     # noqa: E402
# Where what grows is kept, as the Settings tab sets it (paths.py): read at
# use by every module below that keeps one of them, so a change applies to
# the next write without a restart.
import paths                                                     # noqa: E402


def _catalog_rows_refresh(index):
    """Take a shipped toolchain's newer recipe from the vetted catalog,
    off the request that read the index: each pack is a fetch, and
    a page never waits on one. The table and the bundle carry what was
    taken from the next read on."""
    try:
        shipped = json.loads(toolchains.TOOLCHAINS_FILE.read_text())["toolchains"]
    except (OSError, ValueError, KeyError, TypeError):
        return
    if not catalogrows.wanted(index, shipped) and not catalogrows.kept():
        return

    def run():
        try:
            said = catalogrows.refresh(index, toolpacks.fetch_folder, shipped, toolpacks.validate)
        except Exception as e:                                         # noqa: BLE001 (a catalog's row is never worth a page)
            print(f"[dashboard] catalog rows: {type(e).__name__}: {e}", flush=True)
            return
        for name, why in said:
            print(f"[dashboard] catalog rows: {name}: " + (why or "the catalog's newer recipe is in use"), flush=True)
        toolchains.refresh_packs()
    threading.Thread(target=run, name="catalog-rows", daemon=True).start()





def _catalog_apps_refresh(index):
    """Take a kept Docker app's newer definition from the vetted catalog,
    off the request that read the index, as a shipped toolchain's
    newer recipe is taken: an app is fixed or re-pinned by a catalog commit,
    and a container made from it is then offered the images it names."""
    if not nasapps.wanted(index):
        return

    def run():
        try:
            said = nasapps.refresh(index, toolpacks.fetch_folder)
        except Exception as e:                                         # noqa: BLE001 (a catalog's app is never worth a page)
            print(f"[dashboard] catalog apps: {type(e).__name__}: {e}", flush=True)
            return
        for name, why in said:
            print(f"[dashboard] catalog apps: {name}: " + (why or "the catalog's newer definition is kept"), flush=True)
    threading.Thread(target=run, name="catalog-apps", daemon=True).start()


def no_node_advice(name):
    """What a project with no node can still do, said the same way
    everywhere: a session reads and edits regardless (that is what this
    box is for), and building happens on a node or on GitHub."""
    # Settings is the notebook's view now, and "can push" read as news
    # about a remote beside a repository with no upstream: it is the
    # project's push rights, so it says what to do with them.
    return ("Pick one on the space's notebook Settings"
            + (", or push a commit and let CI build it."
               if projects.may_push(name)
               else ". This space has no push rights either, so CI is not a "
                    "fallback until it does.")
            + " Reading and editing the code needs no node.")


def build_state(name):
    """Where this project's compiling happens, for the Artifacts view: its
    node and what that node carries, or the plain fact that it has none and
    what is left when it does not."""
    if NODES_DOWN:
        return {"node": "", "name": "", "why": "", "push": projects.may_push(name)}
    nid = prefs.get(name)["node"]
    n = nodes.node(nid) if nid else None
    tc = sorted((n.get("reported") or {}).get("toolchains") or {}) if n else []
    return {"node": nid if n else "", "name": n["name"] if n else "",
            "kind": n["kind"] if n else "", "tools": tc,
            "push": projects.may_push(name),
            "why": "" if n else no_node_advice(name),
            # Its agent behind or out of window: a build is refused until
            # the node is updated, and the tab says so before the refusal.
            "gap": nodes.agent_stale(n) if n else "",
            # What its last build took there, so the next one's room is
            # known before it is refused for it.
            "took": nodes.last_took(name)}


def artifacts_of(name):
    """dist/ as the tab lists it, each file carrying what built it when a
    job did (docs/nodes.md §6): the chain lives beside the file, and the
    listing is where somebody asks."""
    return [a | {"prov": workspace.provenance(name, a["path"])}
            for a in artifacts.listing(name)]

# ---- the memory book -------------------------------------------------------
# What Claude remembers about each project, read and edited from the projects
# card. Same arrangement as toolchains above: its own file, handed what it needs.
import memory                                                    # noqa: E402


# ---- the shared to-do list -------------------------------------------------
# The one surface both sides write: the operator adds an item, a session adds
# one and ticks it off. bb-tty puts the open items in front of every Claude
# session it starts, which is the whole reason it is worth having.
import roadmap                                                   # noqa: E402


# ---- what a session is handed ----------------------------------------------
# The three above, assembled in the order a session reads them. bb-tty asks
# for this rather than joining them itself, and the Briefing tab draws the
# same string rather than its own idea of it.
import preamble                                                  # noqa: E402
def live_block():
    """The build this controller is running, for the briefing every session
    starts with: the fact a session otherwise assumes. Short,
    and pointing at the verbs that answer the rest."""
    st = image_stamp()
    what = st.get("version") or (st.get("rev") or "")[:12] or "an unstamped image"
    when = f", built {st['built']}" if st.get("built") else ""
    return ("## What is live\n\n"
            f"The controller is AerieOS {what}{when}. A fix pushed since is not "
            "running until the operator rebuilds; `aerie status` says what is, `aerie catchup` "
            "what changed since, and this line is from the moment this session started.")


# ---- a new project's brief -----------------------------------------------------
# What its maker wants built, kept out of CLAUDE.md and handed to the first
# session instead, through a dialog on the first Start agent press: brief.py.
import brief                                                     # noqa: E402


# ---- a project's design language and its pages ------------------------------
# What the project looks like, kept: colors as tokens, type, shape, space and
# the operator's rules, and pages laid out as labeled blocks; a prompt a
# session is pointed at and docs/design-language.md written from it: design.py.
import design                                                    # noqa: E402

# The notebook's wiki: a repository of the controller's own per
# project, pushed with the project's granted rights and nothing the tree says.
import wiki                                                      # noqa: E402
import undo                                                      # noqa: E402

# A project's CI on GitHub's own runners: its runs and a failed job's
# log, read with the controller's credential for a session that has none.
import cilogs                                                    # noqa: E402
# ...and watched: once a day per project with workflows, and at once
# when a project is linked; the Git view, aerie catchup and the bell read it.
import ciwatch                                                   # noqa: E402

# ---- the standing model and effort -----------------------------------------
# One preference for every send, on its own card; see the module docstring
# for why it stopped being a question inside each send box.
import logs                                                      # noqa: E402
import idle                                                      # noqa: E402

import prefs                                                     # noqa: E402
import proofs                                                    # noqa: E402


def _project_node_gpu(project):
    """Whether the project's own node reports an NVIDIA card: what decides
    the briefing's GPU section."""
    if NODES_DOWN:
        return False
    nid = (prefs.get(project) or {}).get("node") or ""
    n = nodes.node(nid) if nid else None
    return bool(n and (n.get("reported") or {}).get("gpu_card"))


# ---- the dev instance ------------------------------------------------------
# A project's compose app, built and run on the sandbox VM's daemon. The
# module's docstring carries the security reasoning.
import devapp                                                    # noqa: E402
import devactions                                                # noqa: E402
import home                                                      # noqa: E402
import containers                                                # noqa: E402
import nasapps                                                   # noqa: E402
import nginxproxy                                                # noqa: E402
import imagecheck                                                # noqa: E402
import relocate                                                  # noqa: E402
import tunnel                                                    # noqa: E402
import storage                                                   # noqa: E402
import db                                                        # noqa: E402
import nodes                                                     # noqa: E402
import history                                                   # noqa: E402
import extmounts                                                 # noqa: E402
import storebackups                                              # noqa: E402
import roothooks                                                 # noqa: E402
import poolkeys                                                  # noqa: E402
import packconfig                                                # noqa: E402
import termws                                                    # noqa: E402
import tokenkeys                                                 # noqa: E402
import nodeagents                                                # noqa: E402
import projsessions                                              # noqa: E402
import turns                                                     # noqa: E402


def net_nudge():
    """Every session-net node says hello again (nodes.session_net_nudge),
    after a write that already succeeded: a container changing hands, an
    instance made or removed. What it reads is the store, so that is the
    one fault it absorbs, logged; the answer the caller sends is unchanged."""
    try:
        nodes.session_net_nudge()
    except sqlite3.Error as e:
        print(f"[dashboard] session network nudge skipped: {e}", flush=True)


# ---- a node's CI runners ----------------------------------------------------
# The root-only helper that keeps each runner's token and mints from it, and
# the list the Runner card draws: runners.py.
import runners                                                   # noqa: E402


# The controller's own runner (docs/nodes.md §2, phase 4): the thread that
# takes compose and local exec jobs off the queue and runs them here. devactions
# registers its compose runner through configure(), so the queue is the seam
# between the two and neither imports the other.
import jobs                                                      # noqa: E402

# ---- what the page may type into a terminal -------------------------------------
# The tables, the pins, the operator's own lists and the typing itself:
# macros.py. A node's session is typed into through its agent.
import macros                                                    # noqa: E402


# ---- the Profile tab -------------------------------------------------------------
# An account's own settings, read and saved: profiletab.py.
import profiletab                                                # noqa: E402
# Two-factor sign-in: the authenticator, passkeys and recovery codes.
import mfa                                                       # noqa: E402


# The install key made by the install and changed from the page, and each
# account's own key for its sign-ins on the nodes: what the nodes
# report of their seals decides when a key before today's can go.
import accountkeys                                               # noqa: E402
import logins                                                    # noqa: E402
import unlocks                                                   # noqa: E402
import installkey                                                # noqa: E402


def _node_seals():
    return {n["id"]: (n.get("reported") or {}).get("tokseal") for n in nodes.node_list(all=True)}


# The bell's rows sent elsewhere, per person (reach.py): the
# destinations each keeps on Profile.
import reach                                                     # noqa: E402


# A model router on a node (router.py): LiteLLM with the
# provider keys, Ollama beside it, a key per allowed project.
import router                                                    # noqa: E402
# Connected services (the connections rule): every credential
# the install holds for an outside service but a person's own, each kind
# saying what it holds and how one is forgotten, the ledger beside them who
# added each and when, its last use and its expiry.
import connections                                               # noqa: E402
# The install's own: the services Controller settings holds a token for.
CONNECTED_SETTINGS = {"tunnel_token": ("Cloudflare tunnel token", "the tunnel that serves this controller"),
                      "cf_api_token": ("Cloudflare API token", "the tunnel's hostnames and DNS records")}


def _conn_settings():
    d = settings.load()
    go = {"tunnel_token": ["network", ""], "cf_api_token": ["network", ""]}
    return [{"ref": k, "name": name, "uses": uses, "sealed": sealtext.is_sealed(str(d[k])), "go": go[k]}
            for k, (name, uses) in CONNECTED_SETTINGS.items() if d.get(k)]


def _conn_git():
    """A space's own token: kept for the space, not given by a person (whose
    own is on their Profile)."""
    base = STATE / "gitcreds"
    out = []
    for f in sorted(base.iterdir()) if base.is_dir() else []:
        if f.is_file() and gitcreds.own_line(f.name):
            out.append({"ref": f.name, "name": registry.label(f.name) or f.name, "sealed": sealtext.is_sealed(f.read_text(errors="replace")),
                        "uses": "git push and pull for the space's repositories", "go": ["project", f.name]})
    return out


def _conn_router():
    """A node's model router's provider keys, shared by the spaces it allows."""
    out = []
    for nid, rec in router._load().items():
        where = (nodes.node(nid) or {}).get("name") or nid
        for pid, v in (rec.get("providers") or {}).items():
            out.append({"ref": f"{nid}/{pid}", "name": f"{router.PROVIDERS.get(pid, {}).get('label', pid)} key on {where}",
                        "sealed": sealtext.is_sealed(str(v)), "uses": "the model router's calls to the provider", "go": ["router", nid]})
        for c in rec.get("custom") or []:
            if c.get("key"):
                out.append({"ref": f"{nid}/custom/{c['name']}", "name": f"{c['name']}'s key on {where}",
                            "sealed": sealtext.is_sealed(str(c["key"])), "uses": "the model router's calls to that endpoint", "go": ["router", nid]})
    return out


def _router_keys_said(nid, providers, custom, by):
    """Each router key a save gave or cleared, for Connected services:
    the router's page and its node's Configure both save them."""
    for pid, v in providers.items() if isinstance(providers, dict) else ():
        if str(v or "").strip() == "clear":
            connections.gone("router", f"{nid}/{pid}")
        elif str(v or "").strip():
            connections.added("router", f"{nid}/{pid}", by=by)
    for c in custom if isinstance(custom, list) else []:
        if isinstance(c, dict) and str(c.get("key") or "").strip():
            connections.added("router", f"{nid}/custom/{str(c.get('name') or '').strip().lower()}", by=by)


def _conn_router_forget(ref, by):
    nid, _, rest = ref.partition("/")
    if rest.startswith("custom/"):
        name = rest[len("custom/"):]
        keep = [{"name": c["name"], "base": c["base"], "key": ""} for c in router.record(nid).get("custom") or [] if c.get("name") != name]
        got = router.set_keys(nid, {"custom": keep})
    else:
        got = router.set_keys(nid, {"providers": {rest: "clear"}})
    if not got.get("error") and router.record(nid).get("deployed"):
        gpu = bool(((nodes.node(nid) or {}).get("reported") or {}).get("gpu_card"))
        got = router.apply(nid, containers, devactions, devapp, gpu)
    return got


def _conn_setting_forget(ref, by):
    return settings.set_many({ref: ""})


def _conn_git_forget(ref, by):
    projects.forget_token(ref)
    return {"ok": True}


# The Kubernetes clusters: each a connection shared by spaces,
# its credential sealed under the install key like the router's keys.
import clusters                                                  # noqa: E402
import kube                                                      # noqa: E402
# A space's environments on those clusters: each a namespace
# kube.py makes ready with the cluster's credential, labeled with the space's
# id, which never changes, and this install's mark.
# k3s on a node: a service from the Library, added to
# Clusters with the bootstrap token it was made with.
import k3s                                                       # noqa: E402
# A repository's build sent to one of those environments: an
# exec job on a node of its own that runs Docker, its tokens in secret_env.
import deploys                                                   # noqa: E402


def _session_deploy(name, act, env, ref, principal, uid, asker, allowed_by=""):
    """A session's deploy or rollback started: on its own
    where the dial says auto, or once a person allowed it on the bell. As
    the session's own job; its registry's token is its account's own."""
    said = (f"a session of {asker}" if asker else "a session") + (f", allowed by {allowed_by}" if allowed_by else "")
    r = (deploys.start(name, env, ref, principal, uid, said) if act == "deploy"
         else deploys.rollback(name, env, principal, uid, said))
    if r.get("ok"):
        db.audit(principal, f"deploy-{act}", repos.key_of(name), {"repo": name, "env": env, "ref": ref,
                                                                  "commit": r.get("commit"), "job": r.get("job"),
                                                                  **({"allowed_by": allowed_by} if allowed_by else {})})
    return r


def _deploy_on(name, when, refs, uid, asker, by_session):
    """What a push or a release starts: each environment of
    the space whose `when` is a push to one of `refs` ({branch: commit}),
    or a release (`refs` {tag: commit}), deployed at that commit. A
    person's push or release starts them; a session's is under the space's
    Deploy to Kubernetes dial as aerie k8s deploy is (deny starts nothing,
    ask puts each to the owner, auto starts it), and an environment marked
    production asks a person whatever the dial says. In a thread of its
    own: the push or the release it follows has already answered."""
    def run():
        try:
            key = repos.key_of(name)
            principal = f"session:{name}" if by_session else (f"user:{asker}" if asker else "system:deploy-on-" + when)
            said = f"a push to {next(iter(refs))}" if when == "push" else f"the release {next(iter(refs))}"
            for e, ref, how in deploys.triggered(kube.envs(key), when, refs, by_session,
                                                 prefs.get(name)["kube"] if by_session else "auto"):
                if how == "ask":
                    phone.ask_deploy(f"{said}, by {asker or 'a session'}", name, "deploy", e, ref, membership.owner_of(key),
                                     membership.owner_name(key) or "the space's owner", asker_name=asker,
                                     principal=principal, uid=uid)
                    continue
                r = deploys.start(name, e["name"], ref, principal, uid, f"{asker or 'a session'}, on {said}")
                if r.get("ok"):
                    db.audit(principal, "deploy-on-" + when, key, {"repo": name, "env": e["name"], "ref": ref, "job": r["job"]})
                else:
                    print(f"[deploy] {name} to {e['name']} on {when}: {r.get('error')}", flush=True)
        except Exception as x:                                                    # noqa: BLE001
            print(f"[deploy] {name} on {when}: {type(x).__name__}: {x}", flush=True)
    threading.Thread(target=run, name=f"deploy-on-{when}", daemon=True).start()

# What runs in an environment, and Restart and Scale on it,
# always through the environment's own deployer.
import kubeview                                                  # noqa: E402
import kubeexec                                                  # noqa: E402


def _acting_name():
    """The account whose request this is, by name, for the ledger: the git
    work's acting account (gitcreds.ACTING), or nobody's."""
    uid = gitcreds.acting()
    return next((u.get("name") or "" for u in users.all_users() if uid and u.get("uid") == uid), "")


# An account's conversations with Claude as a download: transcripts.py.
import transcripts                                               # noqa: E402

# The VM manager: its records, the jobs it queues, and what becomes of
# them; a session's ask through the same machinery a container's goes.
import vms                                                       # noqa: E402


def _catalog_pin(url, commit, sha256, path=""):
    """The kept index's pack entry pinning exactly this url, commit, sha256
    and folder, withdrawn ones left out, or None."""
    return catalogindex.pinning(catalogindex.index(settings.get("catalog_url") or None).get("index"), url, commit, sha256, path)


def _keep_fixture_agents():
    """The agent packs a test is handed (agents.fixture_dir), kept as packs
    at its start, said in the log where one could not be. Nothing on any
    install: no coding agent comes with AerieOS."""
    kept = False
    for agent_id in agents.fixture_ids():
        try:
            r = toolpacks.keep_fixture(Path(agents.fixture_dir()) / agent_id)
        except Exception as e:                                         # noqa: BLE001 (one agent's pack never keeps the dashboard from starting)
            r = {"error": f"{type(e).__name__}: {e}"}
        if r.get("error"):
            print(f"[dashboard] {agent_id}'s pack was not kept: {r['error']}", flush=True)
        kept = kept or bool(r.get("kept"))
    if kept:
        toolchains.refresh_packs()


def _pack_from_catalog(entry, by, may_root=False):
    """A pack from the vetted catalog kept at the commit the signed index
    pins, its sha256 checked: what the Library's Install keeps,
    for a session's ask allowed or its dial at auto."""
    # One written in a format this build has not met is not fetched.
    past = catalogindex.too_new(entry, catalogindex.known(settings.get("catalog_url") or None))
    if past:
        return {"error": f"{entry['name']} {past}"}
    shipped = {r["name"] for r in toolchains.load_toolchains()}
    return toolpacks.add(entry["url"], entry["commit"], by, shipped, sha256=entry["sha256"],
                         tier=packformat.tier_of(entry.get("tier")), path=entry.get("path") or "", may_root=may_root,
                         # One of AerieOS's own is the signed index's to say, never the request's.
                         official=entry.get("tier") == "official")


def _catalog_pack(name):
    """The vetted catalog's tool pack entry of this name, withdrawn ones
    left out, or None: what a session's aerie tool install names when it is
    no toolchain AerieOS ships."""
    return catalogindex.named(catalogindex.index(settings.get("catalog_url") or None).get("index"), name)


def _with_vmnets(nid, own):
    """Each project's own reach on a node, with the networks its sessions
    reach VMs on there: its own and its space's other repositories', and no
    other space's (vms.with_nets)."""
    return vms.with_nets(nid, own, lambda p: repos.members(repos.key_of(p)))


def _vm_do(principal, project, req, session):
    """One VM verb for `project`: new is vms.create, onto the project's own
    nodes for a session and any VM host for a person; an ISO's fetch or
    removal is vms.iso; the rest vms.act."""
    if field(req, "action") in ("iso-add", "iso-rm"):
        return vms.iso(principal, field(req, "action"), req)
    if field(req, "action") == "vbios":
        return vms.vbios(principal, req, bool(req.get("_admin")))
    if field(req, "action") == "clone":
        return vms.clone(principal, project, req, admin=bool(req.get("_admin")), session=session)
    if field(req, "action") == "new":
        allowed = devapp.nodes_of(project) or [] if session else [n["id"] for n in vms.hosts()]
        return vms.create(principal, project, req, allowed, session=session, admin=bool(req.get("_admin")))
    return vms.act(principal, project, field(req, "name"), field(req, "action"), dict(req, _session=session))


# AerieOS's own scanners on each node (scanners.py): deployed and
# run as compose and scan jobs there, their reports sent up.
import scanners                                                  # noqa: E402

# ---- the version ----------------------------------------------------------
# One identity per project, rendered per target; the module's docstring says
# why one literal string cannot work. Handed the two notebook halves as well:
# the case for a bump is "what has happened since the target last moved", and
# only the roadmap's and the tracker's dated logs know that.
import changelog                                                 # noqa: E402


# A line reworded or merged on the notebook's Changelog editor keeps the bugs
# it answers (bugs.relink_changelog): the space is the folder it is under.
def _changelog_relinked(d, olds, new):
    try:
        project = Path(d).resolve().relative_to(WORKSPACE.resolve()).parts[0]
    except (ValueError, IndexError):
        return
    bugs.relink_changelog(project, olds, new)


def _changelog_bugs(project, comp="", groups=None):
    """What the changelog editor shows of the tracker: the bugs each
    line answers, by its words, and, for a fixed bug tied to none, the lines
    naming a commit that fixed it (found); the fixed bugs a line can be tied
    to, newest first; and the ones the next release owes a line
    (releasegaps.gaps), each with whether the last release had it."""
    with bugs._lock:
        rows = list(bugs.load()["projects"].get(project) or [])
    ties = {}
    for b in rows:
        for w in b.get("changelog") or []:
            if isinstance(w, str):
                ties.setdefault(w, []).append(b["id"])
    tied = {i for ids in ties.values() for i in ids}
    found = {}
    for b in rows:
        fix = [str(c)[:7] for c in b.get("commits") or [] if isinstance(c, str)]
        if b.get("status") != "fixed" or not fix or b["id"] in tied:
            continue
        for g in groups or []:
            for e in g.get("entries") or []:
                if any(str(sh)[:7] in fix for sh in e.get("shas") or []):
                    found.setdefault(" ".join(str(e.get("text") or "").split()), []).append(b["id"])
    fixed = sorted((b for b in rows if b.get("status") == "fixed"), key=lambda b: -int(b.get("closed_at") or 0))[:300]
    owed = []
    try:
        import releasegaps                                       # noqa: PLC0415  (beside this file)
        releasegaps.configure(version_mod=version, bugs_mod=bugs, changelog_mod=changelog)
        owed = [{"id": r["id"], "carried": r.get("carried"), "why": r.get("why", "")}
                for r in (releasegaps.gaps(project, comp).get("owed") or [])]
    except Exception as e:                                       # noqa: BLE001  (the editor opens without it)
        print(f"dashboard: changelog: what the release owes could not be read for {project}: {e}", file=sys.stderr)
    return {"ties": ties, "found": found, "owed": owed,
            "fixed": [{"id": b["id"], "title": str(b.get("title") or "")[:200], "commits": b.get("commits") or []}
                      for b in fixed]}
import claudegrant                                              # noqa: E402


def _signin_done(j, state):
    """A coding agent's sign-in job ended on a node (nodes.on_done): one
    that succeeded takes the refused mark off that node's row for the
    account, since the provider just took a sign-in there."""
    spec = (j or {}).get("spec") or {}
    if state != "succeeded":
        return None
    home = home_for(str(spec.get("uid") or ""))
    if home:
        claudegrant.accepted(home, (j or {}).get("node") or "", str(spec.get("agent") or ""))
    return None

# ---- the node agent's channel -----------------------------------------------------
# The verbs behind /api/v1/agent/: channel.py.
import channel                                                   # noqa: E402


def _releaser(project, comp, asker_name, principal, dev=False, pre=""):
    """A session's release, run as the Artifacts view's Release runs it
    (version.verb's release), under the asking account's commit identity
    and with the project's own credentials."""
    # The asker's commit identity, else the project's owner's: a relayed bb
    # carries a token minted for the project and no account.
    who = (users.get(asker_name) if asker_name else None) or users.get(membership.owner_name(project) or "") \
        or {"name": asker_name or agents.SESSION_WORD}
    return version.verb(project, "release", {"component": comp, "dev": bool(dev), "pre": pre or ""}, who, principal)


def _release_editor(project, plan, asker_name="", principal=""):
    """An edit of a published release, made here with the project's
    own token, which the session never holds: the notes replaced, the
    files attached that edit_plan checked."""
    r = forgerelease.edit(project, plan)
    if not NODES_DOWN:
        db.audit(principal, "version-release-edit", project,
                 {"tag": plan.get("tag"), "notes": plan.get("notes") is not None,
                  "files": [x["name"] for x in plan.get("files") or []], "error": r.get("error") or ""})
    said = forgerelease.edit_said(r)
    return ({"error": said, "forge": r.get("forge") or ""}, 400) if r.get("error") else ({"edited": r, "said": said}, 200)


def _release_remover(project, plan, asker_name="", principal=""):
    """Files taken off a published release, its own ask,
    with the project's own token."""
    r = forgerelease.remove(project, plan)
    if not NODES_DOWN:
        db.audit(principal, "version-release-remove", project,
                 {"tag": plan.get("tag"), "files": [x["name"] for x in plan.get("files") or []],
                  "removed": r.get("removed") or [], "error": r.get("error") or ""})
    said = forgerelease.remove_said(r)
    return ({"error": said}, 400) if r.get("error") else ({"removed": r, "said": said}, 200)


def _release_withdrawer(project, plan, asker_name="", principal=""):
    """A release and its tag deleted on the forge with the project's own
    token, and the tag taken out of the controller's copy
    too, so the number can be released again from a fixed commit."""
    r = forgerelease.withdraw(project, plan["tag"])
    if r.get("tagged") or not r.get("error"):
        version._git(project, "tag", "-d", plan["tag"])
    if not NODES_DOWN:
        db.audit(principal, "version-release-withdraw", project,
                 {"tag": plan.get("tag"), "release": bool(r.get("release")), "tagged": bool(r.get("tagged")),
                  "error": r.get("error") or ""})
    said = forgerelease.withdraw_said(r)
    return ({"error": said}, 400) if r.get("error") else ({"withdrawn": r, "said": said}, 200)


# What a space's Agents-may dial says at deny (_dialed), by dial: what Claude
# does not do, and the dial's name in the space's settings.
DIALS = {"release": ("release it", "Tag and publish a release"),
         "kube": ("deploy it to Kubernetes", "Deploy to Kubernetes"),
         "schedules": ("set its schedules", "Set schedules"),
         "sign": ("sign its builds", "Sign a build"),
         "keys": ("manage its signing keys", "Manage signing keys")}
# The grant each dial stands for, which the session's account must hold as
# well: the dial says what a session may do on its own, the roles what its
# person may do at all (a session released on a
# dial set to auto for an account with no Releases Write).
DIAL_ACTION = {"release": "version", "sign": "signing", "keys": "signing", "kube": "deploy"}

# /api/version's actions, each a row (Handler._version): `persons`, what a
# session is told where the action is a person's alone; `elsewhere`, what a
# session on another space is told; `ask`, the permission a person at the
# page needs on the space; `dial` and `instead`, the Agents may dial a
# session's ask goes through and what a person does where it says deny;
# `run`, the one call; `audit`, the row written when it answers ok. An
# action with no row of its own is the last one: the panel's bump, release,
# init, unbump and policy, a person's with the version area.
def _asker(who):
    return str((users.account_of(who) or {}).get("name") or "")


VersionAct = collections.namedtuple("VersionAct", "persons elsewhere ask dial instead run audit", defaults=("", "", "", "", "", None, ""))
_PANEL_ONLY = ("a session moves its version with aerie version bump, under the space's policy, "
               "and releases with aerie version release")
VERSION_ACTS = {
    # aerie version release, and its rehearsal's look (dry): a session's on
    # its own space under the Release dial, a person's with the version area.
    "release:asked": VersionAct(
        elsewhere="a session releases its own space and no other", ask="version", dial="release",
        instead="; a person cuts it with Release on the Artifacts view",
        run=lambda name, act, req, who, principal, mode: version.asked_release(name, req, mode, _asker(who), principal)),
    # The drafts waiting to be read and published, for whoever sees the space.
    "release-drafts": VersionAct(
        elsewhere="a session reads its own space's drafts and no other",
        run=lambda name, act, req, who, principal, mode: releasefiles.drafts(name)),
    # Reading a draft and publishing it is a person's, whatever the dial.
    "release-draft-notes": VersionAct(
        persons="a release is published by a person, once its notes are read: the Artifacts view's Drafts", ask="version",
        run=lambda name, act, req, who, principal, mode: releasefiles.draft(
            name, act, field(req, "tag"), req.get("notes") if isinstance(req.get("notes"), str) else None)),
    "release-publish": VersionAct(
        persons="a release is published by a person, once its notes are read: the Artifacts view's Drafts", ask="version",
        run=lambda name, act, req, who, principal, mode: releasefiles.draft(
            name, act, field(req, "tag"), req.get("notes") if isinstance(req.get("notes"), str) else None),
        audit="release-publish"),
    # ask puts the question to the space's own session: anybody's on it.
    "ask": VersionAct(persons=_PANEL_ONLY, run=lambda name, act, req, who, principal, mode: version.verb(name, act, req, who, principal)),
    "": VersionAct(persons=_PANEL_ONLY, ask="version",
                   run=lambda name, act, req, who, principal, mode: version.verb(name, act, req, who, principal)),
}

# /api/signing's actions, each a row (Handler._signing). A session's:
# `check`, what is refused before its dial is read; `dial` and `instead`, the
# Agents may dial its ask goes through and what a person does where it says
# deny; `run`, the one call, handed the dial's answer. A person's: `ask`,
# which is `unlocked` (working on the space), `space-owner` (with
# `owner_does`, what only the owner does), or a permission on the space; and
# `run`. An action with no row of its own is the last one.
SigningAct = collections.namedtuple("SigningAct", "check dial instead ask owner_does run", defaults=(None, "", "", "", "", None))
SIGNING_ELSEWHERE = "a session signs with aerie sign, which never hands it the key; the keys are a person's to manage"
SIGNING_SESSION_ACTS = {
    # aerie sign status: read only, under no dial.
    "release": SigningAct(run=lambda name, act, req, who, principal, mode: releasesign.looked(name)),
    # aerie sign release: the Signing view's retry, under Sign a build.
    "release-sign": SigningAct(
        check=lambda name, req: releasesign.unsignable(name, field(req, "tag"), "--again needs a release's tag after it, as aerie sign status lists them"),
        dial="sign", instead="; a person presses Look for unsigned APKs now in the Signing view",
        run=lambda name, act, req, who, principal, mode: releasesign.asked(name, req, mode, _asker(who))),
    # Manage signing keys: which there are, and a new key, a package's key
    # or a rotation proposed, under its own dial.
    **{act: SigningAct(dial="keys", run=lambda name, act, req, who, principal, mode: signing.asked_keys(name, act, req, mode, _asker(who)))
       for act in ("keys", "generate", "map", "rotate")},
    # aerie sign: its own space's build, under Sign a build.
    "": SigningAct(dial="sign", instead="; a person signs from the Artifacts view",
                   run=lambda name, act, req, who, principal, mode: signing.asked_sign(name, req, mode, _asker(who), principal)),
}
SIGNING_PERSON_ACTS = {
    # Signing a build with a key already kept is working on the space, not
    # administering it.
    "sign": SigningAct(ask="unlocked", run=lambda name, act, req, who, principal, mode: signing.start(
        principal, name, field(req, "file"), field(req, "route"), field(req, "key"))),
    "backup-password": SigningAct(ask="space-owner", owner_does="sets its backup password",
                                  run=lambda name, act, req, who, principal, mode: signing.set_backup_password(
                                      name, str(req.get("current") or ""), str(req.get("new") or ""), by=str(who.get("name") or ""))),
    # Listing is for whoever sees the space: no secret is in it.
    "list": SigningAct(run=lambda name, act, req, who, principal, mode: signing.asked(req, who, by=str(who.get("name") or ""))),
    # Look for the space's unsigned release APKs now, and sign one again.
    "release-sign": SigningAct(ask="signing", run=lambda name, act, req, who, principal, mode: releasesign.signed_now(name, field(req, "tag"))),
    # Adding, replacing and removing a key, and its backup: the signing area's.
    "": SigningAct(ask="signing", run=lambda name, act, req, who, principal, mode: signing.asked(req, who, by=str(who.get("name") or ""))),
}

# The changes to a published release, by /api/version's action
# (_release_change). `does` is the word a session on another space is refused
# with, `newest` whether the newest tag stands for one not named, `instead`
# what a person does where the dial says deny, `plan` what would change
# (name, tag, body), checked before anybody is asked, `do` the change and
# `ask` the request queued for the owner; `asks` holds a session to asking
# whatever the dial.
ReleaseChange = collections.namedtuple("ReleaseChange", "does newest instead plan do ask asks")
RELEASE_CHANGES = {
    # Files off a published release: its own ask, never part of an edit.
    "release-remove": ReleaseChange(
        "changes", True, ", which taking a file off its release is part of; a person removes it on the forge",
        lambda name, tag, req: forgerelease.remove_plan(name, tag, req.get("remove") if isinstance(req.get("remove"), list) else []),
        _release_remover, phone.ask_release_remove, False),
    # A release and its tag taken back together: always a
    # person's answer, since nothing undoes it; a session asks, a person at
    # the panel does it.
    "release-withdraw": ReleaseChange(
        "withdraws", False, ", which withdrawing one is part of; a person deletes it on the forge",
        lambda name, tag, req: forgerelease.withdraw_plan(name, tag),
        _release_withdrawer, phone.ask_release_withdraw, True),
    # aerie version release --edit: the published release's notes and
    # files, every edit its own ask.
    "release-edit": ReleaseChange(
        "edits", True, ", which an edit of its release is part of; a person edits it on the forge",
        lambda name, tag, req: forgerelease.edit_plan(name, tag, req.get("notes") if isinstance(req.get("notes"), str) else None,
                                                     req.get("attach") if isinstance(req.get("attach"), list) else []),
        _release_editor, phone.ask_release_edit, False),
}

import version                                                   # noqa: E402
import vmtemplate                                                # noqa: E402

# Release's forge half (Gitea and GitLab): the release beside a pushed tag.
import forgerelease                                              # noqa: E402
import lastread                                                  # noqa: E402
import featuresoff                                               # noqa: E402
# A release's APK, built unsigned in CI and signed on the project's node with
# its sideload key: a release made from the panel is looked for at once.
import releasesign                                               # noqa: E402


# The files a release must carry, checked as its CI ends, a
# release short of one said on the bell and a complete one said once.
import releasefiles                                              # noqa: E402


def _release_complete(project, tag, files, draft):
    """A release with every file it must carry, said once to the space's
    owner where what was said is kept: the bell's latest and
    the Notifications page."""
    uid = membership.owner_of(project)
    if uid:
        notices.add(uid, releasefiles.complete_words(registry.label(project), tag, files, draft), go={"to": "signing", "id": project})


def _release_made(project, tag):
    """A release's tag pushed, dev or stable: its unsigned APK expected for
    signing (releasesign.expect) and its files checked later
    (releasefiles.expect). A dev release's page is CI's, so this is not the
    forge's half, which a dev release never reached."""
    releasesign.expect(project, tag)
    releasefiles.expect(project, tag)


# What an agent may do on a project's git host: measured with the
# project's own token here, and the aerie forge relay, which never hands the
# token to a node.
import forgeaccess                                               # noqa: E402

# ---- a node's git, relayed --------------------------------------------------
# Push, fetch, pull and ls-remote from a session on a node, done in a
# repository of the controller's own rather than in the tree the session can
# write: gitrelay.py.
import gitrelay                                                  # noqa: E402


# ---- the bb relay -----------------------------------------------------------
# A bb verb from a session on a node, run here (roadmap #24): which verbs
# travel and what a token may do with them are bbrelay.py's.
import bbrelay                                                   # noqa: E402

import pushscan                                                  # noqa: E402


def _push_approved(rec, by):
    """A held push approved on the bell: the flagged lines okayed
    for the project, then the push, unscanned, in the relay's own
    repository, as the session's bb would have run it."""
    pushscan.okay(rec.get("project") or "", rec.get("findings") or [], by)
    to = str(rec.get("to") or "")
    # Approved for its flagged lines, not for its workflow files.
    project = rec.get("project") or ""
    # ...and for the commits that were read: a branch that moved between the
    # hold and the Approve is refused, since what would go nobody was shown.
    # (An ask kept by a build before this one names none, and goes as it did.)
    return gitrelay.run(project, rec.get("cwd") or str(WORKSPACE / project),
                        "push", rec.get("args") or [], scan=False, uid=to if to.startswith("u_") else "",
                        workflows=forgeaccess.override(project).get("workflows") != "deny",
                        only=rec.get("read") if isinstance(rec.get("read"), dict) else None)


# ---- a session's hooks, from a node -------------------------------------------
# The overlap notes, the chat feed, the catch-up and the turn queue, posted by
# a node's hooks with the session's token (roadmap #24): hooks.py.
import hooks                                                     # noqa: E402


# Written by entrypoint.sh once every startup hook has finished. Named here as
# well as in lib/common.sh, which is the cost of the marker crossing the
# bash/python line; the comment there carries the reasoning.
BOOT_READY_FILE = Path(os.environ.get("BOOT_READY_FILE") or product.found("/run", "{slug}-ready"))
BOOT_WAIT = 180
BOOT_GRACE = 300


# When this process started, for the one question only it can answer: which
# nodes have dialed in since.
STARTED = time.time()
NODE_WAIT = 300


_DOWN = []


def _went_down():
    """When the controller last heard any node before this start: when it
    stopped, near enough. A crash an hour long put every node outside a
    quarter hour of the start, so none was waited for and the doctor's
    first run said each one was not dialing in (19 Oct). Read once: a node
    dialing in again takes its stamp out of the reckoning."""
    if not _DOWN:
        seen = [float((n.get("agent") or {}).get("last_seen") or 0)
                for n in nodes.node_list() if n.get("kind") == "agent"]
        _DOWN.append(max([s for s in seen if s < STARTED] or [STARTED]))
    return _DOWN[0]


def _reconnecting(n):
    """Whether a node not dialing in is one this controller heard shortly
    before it went down, and is still inside the start's wait for it: the
    agent reconnects on its own clock, so it is coming back, not down."""
    seen = float((n.get("agent") or {}).get("last_seen") or 0)
    if not time.time() - STARTED < NODE_WAIT or seen >= STARTED:
        return False
    return _went_down() - 900 < seen


def wait_for_nodes(limit=NODE_WAIT):
    """Hold until every node that was alive when this controller went down
    has dialed in again, or give up.

    The same race wait_for_boot closes, one step further out. An update
    restarts the controller and every agent reconnects on its own schedule
    (a Rocky node took over two minutes on 18 Sep), so a doctor run in
    that window says "not dialing in" and "no node can run a session" about
    nodes that are fine, and keeps saying it for doctor.EVERY. Only nodes
    heard in the quarter hour before the controller went down are waited
    for: one that had been off for a day is not coming back because the
    controller did.
    """
    if NODES_DOWN:
        return
    end = time.time() + limit
    while time.time() < end:
        try:
            rows = nodes.node_list()
            down = _went_down()
            owed = [n for n in rows
                    if n.get("kind") == "agent"
                    # Whole seconds: last_seen is stamped as an int, so a node
                    # that dialed in the same second this started (48 against
                    # 48.6) is back, not owed until its next heartbeat.
                    and down - 900 < float((n.get("agent") or {}).get("last_seen") or 0) < int(STARTED)]
        except Exception as e:                                   # noqa: BLE001
            # A wait at startup, not a step of it: the store unreadable or a
            # row malformed means nobody is waited for, said once here.
            print(f"[dashboard] not waiting for nodes: {type(e).__name__}: {e}", flush=True)
            return
        if not owed:
            return
        time.sleep(5)


def wait_for_boot():
    """Hold until the container has finished starting, or give up.

    This dashboard is started BY hook 15 and the hooks after it are still
    running. A `aerie doctor` run inside that window does not report an early
    truth, it reports a falsehood; and doctor.EVERY is half an hour, so it
    stuck. Measured when a GPU still booted here: doctor cached at +46s and
    the thing it was asking about came up at +48s, so the card was wrong
    until somebody pressed refresh. The operator's remedy for that message is
    to restart the container, which runs the same race again, so it read as
    the fault
    recurring rather than as a stale answer.

    It does not care whether the wait succeeded: a dashboard started outside the
    entrypoint (`aerie dashboard dev`, the test harness, an image whose entrypoint
    predates the marker) has none coming, and checking anyway is the behavior
    this has always had. So the wait ends on the container's own age as well as
    on a clock: mid-boot is the only time a missing marker means anything, and
    at that point pid 1 is under a minute old.
    """
    for _ in range(BOOT_WAIT * 2):
        if BOOT_READY_FILE.exists():
            return True
        if _container_age() > BOOT_GRACE:
            return False
        time.sleep(0.5)
    return False


def _container_age():
    """Seconds since pid 1 started, which is this container's own age.

    Not /proc/uptime: under Docker that is the HOST's, four days here on a
    container three minutes old, so it answers a different question entirely.
    And not the mtime of /proc/1, which this used to read: that is when the
    kernel made the directory's inode, and it makes it again whenever it is
    evicted, so a process twenty minutes old read as two. Then the doctor
    waited out the boot, three minutes, and the suite's first page timed out
    on a Doctor card that had not come (19 Sep, in a session's view, where
    pid 1 is bb-session and there is no ready marker to end the wait early).
    The start time itself: /proc/1/stat's 22nd field, in clock ticks since
    the machine booted, on top of /proc/stat's btime.
    """
    try:
        with open("/proc/1/stat") as f:
            ticks = int(f.read().rsplit(")", 1)[1].split()[19])
        with open("/proc/stat") as f:
            btime = next(int(line.split()[1]) for line in f if line.startswith("btime "))
        return max(0.0, time.time() - (btime + ticks / os.sysconf("SC_CLK_TCK")))
    except (OSError, ValueError, IndexError, StopIteration):
        return float("inf")     # cannot tell: treat it as "not booting"


# ---- aerie doctor, cached for the Doctor card: doctor.py ----------------------
import doctor                                                    # noqa: E402


def _port_answers(nid, port):
    """True when something on node `nid` accepts a connection on `port`,
    asked at the address it dials in from; None where that is not known."""
    n = nodes.node(nid) if nid and not NODES_DOWN else None
    addr = ((n or {}).get("agent") or {}).get("addr") or ""
    return ftp._answers(addr, port) if addr else None


def _ftp_node(nid):
    """What ftp.py asks of a node: its name, the address it dials in from,
    and whether its store has the ftp toolchain (None while it has not
    reported its store)."""
    n = nodes.node(nid)
    if not n:
        return None
    has = toolchains.node_has(n)
    return {"name": n.get("name") or nid, "addr": (n.get("agent") or {}).get("addr") or "",
            "has_ftp": ("ftp" in has) if has else None}


# A project's file access over FTP: the store and its checks are
# ftp.py's, the server is the node's (bb-ftpd from the ftp toolchain), and a
# login is relayed by the agent to channel's ftp-auth.
import ftp                                                       # noqa: E402

# The controller's diagnostics: read-only, for an administrator and, behind
# the debug switch and a node's tick, an administrator's session (diag.py).
import diag                                                      # noqa: E402

import reports                                                   # noqa: E402
# A node's projects as a synced copy: the nodes in sync mode a
# project is bound to.
import wssync                                                    # noqa: E402
import claudesync                                                # noqa: E402


def _sync_bound(project):
    if NODES_DOWN:
        return []
    pr = prefs.get(project)
    synced = nodes.sync_node_ids()
    return [i for i in dict.fromkeys([pr.get("node") or "", *(pr.get("nodes") or [])]) if i and i in synced]


# Each project's daily snapshots: what a node gone wrong through its
# synced copy is undone from, kept for the days its settings say.
import snapshots                                                 # noqa: E402
# A person's devices: their tokens, and the door their apps sync a
# project through as a node does (wssync), as far as the editor's door lets
# that person (ftp.access_for).
import devices                                                   # noqa: E402

# The apps a person installs, fetched from this controller's release and
# served from /apps; which of them are offered is the
# Settings page's, set first by the seed file (step 4).
import apps                                                      # noqa: E402
# A newer release for a bare-metal install (releasecheck.py):
# asked of GitHub a while after the start and daily, on the bell and under
# Controller settings, applied as the own node's system job.
import releasecheck                                              # noqa: E402


# Update checks on one clock (checks.py): each check's cadence a
# setting, when it last ran read off its own module, and Check now.
import checks                                                    # noqa: E402
import count                                                     # noqa: E402


def _own_os():
    """What the controller's own machine says of AerieOS,
    or {} where it runs on another system or in a container."""
    nid = _own_node_id()
    n = nodes.node(nid) if nid else None
    return dict(((n or {}).get("reported") or {}).get("os_image") or {})


def _own_host():
    """What the controller's own machine says of its own packages' updates:
    {pending, security, reboot, checked}, or {} where it
    runs on AerieOS or in a container."""
    nid = _own_node_id()
    n = nodes.node(nid) if nid else None
    return dict(((n or {}).get("reported") or {}).get("host_updates") or {})


def _update_in_window(version):
    """The update window's press (releasecheck.window_pass): the image on
    AerieOS, the installer elsewhere, queued on the own node under the
    window's own name and said on the bell by the job as any update is.
    A version the other slot already holds for the next boot is not written
    again: a restart is what it waits for, and that is a person's. What the
    queue answered: its job, or the error it refused with, which the window
    reads to know whether this release was tried at all."""
    nid = _own_node_id()
    if not nid:
        return {"error": "this controller's own machine is not a node here yet"}
    tag = "v" + version
    own_os = _own_os()
    if releasecheck.written(own_os) == version:
        print(f"[dashboard] update window: {tag} is written and waits for a restart", flush=True)
        return {"waits": True}
    r = nodes.node_os_update("system:update-window", nid, tag) if own_os else nodes.node_controller_update("system:update-window", nid, tag)
    print(f"[dashboard] update window: {tag}: {r.get('job') or r.get('error')}", flush=True)
    return r


def _slot_waits():
    """Whether AerieOS on the controller's own machine has a slot written
    that boots next and is not the one running: an update that waits for
    its restart."""
    o = _own_os()
    return bool(o.get("next")) and bool(o.get("slot")) and o["next"] != o["slot"]


def _update_tried():
    """The release the newest image update queued on the controller's own
    machine named, without its v, or "": read off the jobs, for the
    sentence that says which release a boot fell back from."""
    nid = _own_node_id()
    for j in (nodes.jobs_for(nid, 50, type="system") if nid else []):
        spec = j.get("spec") if isinstance(j.get("spec"), dict) else {}
        if spec.get("apply") == "os-update":
            return str((spec.get("config") or {}).get("release") or "").lstrip("v")
    return ""
# A held start on a bare-metal install (held.py): read at the
# start, lifted by Start on This controller, armed for the next restart.
import held                                                      # noqa: E402
# A prepared configuration a stick's first boot handed over
# (firstboot.py): applied once, here, before anybody can sign in or claim.
import firstboot                                                 # noqa: E402
import osinstall                                                 # noqa: E402
import adoptapps                                                 # noqa: E402
import backup                                                    # noqa: E402
# Moving this controller to another home (move.py): the bundle
# and its token, the nodes told, the knock answered once restored here.
# The file explorer (fileexplorer.py): a machine's roots through its agent.
import fileexplorer                                              # noqa: E402
import move                                                      # noqa: E402


def _move_loop():
    """The minute loop: an old controller armed for a move
    asks the new address whether its bundle landed, and a controller a
    move landed on tells the old one, each until answered."""
    while True:
        time.sleep(move.TICK_S)
        try:
            move.tick()
        except Exception as e:                                  # noqa: BLE001 (the loop outlives one bad pass)
            print(f"[dashboard] move: {type(e).__name__}: {e}", flush=True)


def _own_pool_mounts():
    """The mounts of the controller's own machine's pools, as its
    census says them: where a backup copy goes, and where a fresh install
    looks for one."""
    nid = _own_node_id()
    n = nodes.node(nid) if nid else None
    return [p.get("mount") for p in ((n or {}).get("reported") or {}).get("pools") or [] if isinstance(p, dict) and p.get("mount")]


def _backup_dirs():
    """Where the controller's backup copies go: its own pools, and the disks
    and shares under Other disks and shares that Backup copies names
    (a copy off the machine), each one that is on and
    writable, at its folder under /mnt/other."""
    ids = set(str(settings.get("backup_also") or "").split())
    other = [f"/mnt/other/{r['name']}" for r in extmounts.rows()
             if r.get("id") in ids and r.get("on") is not False and not r.get("ro") and r.get("name")]
    return _own_pool_mounts() + other


# The id this machine's system pool is marked with, in the state so a
# backup or a move carries it: a stick that died is restored onto a new one,
# whose own id differs, and the old pool is this controller's all the same.
def _install_id_kept():
    try:
        v = (Path(STATE) / "install-id").read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return v if re.fullmatch(r"[0-9a-f]{32,64}", v) else ""


def _install_id_seen(iid):
    if iid and iid != _install_id_kept():
        p = Path(STATE) / "install-id"
        with contextlib.suppress(OSError):
            p.with_name("install-id.new").write_text(iid, encoding="utf-8")
            os.replace(p.with_name("install-id.new"), p)


def _place_deploy_keys(folder):
    """A moved controller's deploy keys kept by the root helper, which alone
    writes where this home keeps its own: what to say of it."""
    out, why = projects._key_helper(["--take", folder])
    if why:
        return f"the old controller's deploy keys were not kept here ({why}): make each space's key again in its settings"
    n, loaded = (out.split() + ["0", "0"])[:2]
    if n == "0":
        return "the old controller had no deploy keys to bring"
    return (f"{n} deploy keys came with it" + (", loaded" if n == loaded else
            f"; {loaded} loaded now, the rest at the controller's next start (Restart under Controller settings)"))


# ---- revisions -------------------------------------------------------------
# One token per thing a view can depend on. A view says what it watches and is
# told when that moves; it never writes its own "should I re-read?" rule.
#
# Four bugs in one week came from every view inventing that rule out of
# knowledge it did not have: the roadmap's arrows not noticing a session
# start, the Artifacts tab not noticing a phone connect, and the phone view
# polling only when it ALREADY knew about a request, which meant it could
# never learn of the first one. Each was patched where it hurt. This is the
# shape that stops the fifth.
#
# Everything here must be cheap, because it is asked for every second or two.
# Files answer with their mtime; counters answer from memory. Nothing in this
# function runs git, lists tmux, or shells out; that is what makes it
# affordable to ask often, and it is the whole reason it is not snapshot().
def _mtime(path):
    try:
        return int(Path(path).stat().st_mtime_ns)
    except OSError:
        return 0


# A store's revisions(), recomputed only when its file moves.
#
# Those five functions each read and parse a whole state file, which was
# affordable on the fifteen-second poll they were written for and is not on
# the one-and-a-half-second one they moved to. The key is the file's mtime in
# nanoseconds, so a second write in the same second is still a miss, and a
# write from `aerie`, in another process entirely, invalidates this the same way
# the dashboard's own does, because it is the file that is being watched and
# not a counter in here.
_rev_cache = {}


def _cached(path, fn):
    key = str(path)
    m = _mtime(path)
    hit = _rev_cache.get(key)
    if hit is not None and hit[0] == m:
        return hit[1]
    v = fn()
    _rev_cache[key] = (m, v)
    return v


def _derived(path, name, fn):
    """fn(), a value worked out from one store's file (the status read's
    counts and batches), kept while that file is the same file
    (statefile.sig: inode, size and times, looked at once a request). The
    value is shared: a caller that changes it copies it first."""
    key = (str(path), name)
    m = statefile.sig(path)
    hit = _rev_cache.get(key)
    if hit is not None and m is not None and hit[0] == m:
        return hit[1]
    v = fn()
    _rev_cache[key] = (m, v)
    return v


def _ver_rev(name):
    """A space's ver: token, which a read of its version carries too
    (rev_ver), so the view knows a token it has already read up to."""
    return _mtime(WORKSPACE / name / "VERSION")


def _git_rev(name):
    """A space's git: token, the time of its reflog; a read of its Git view
    or its version carries it (rev, rev_git) as it was before the read."""
    return _mtime(WORKSPACE / name / ".git" / "logs" / "HEAD")


def revisions(who=None, projects=None):
    """Every token a view watches, with each node's row read once for all of
    them (nodes.held): the nodes token, the VMs' and the live sessions' each
    read every node's record, three reads of the census on a poll every
    page makes every second or two."""
    with nodes.held():
        return _revisions(who, projects)


def _revisions(who=None, projects=None):
    """Every token a view watches, cheap enough to ask for every second or two.

    `projects` is what the page actually has open: the notebooks, which are
    the only things that watch a per-project key. Without it every project
    pays for every poll, which was affordable while the per-project half was
    three stats and stopped being when the memory stamp joined them. A client
    that sends nothing still gets all of them: `aerie` and the tests do.
    """
    names = [d.name for d in WORKSPACE.iterdir()
             if d.is_dir() and not d.name.startswith(".")] \
        if WORKSPACE.is_dir() else []
    if projects is not None:
        want = set(projects)
        names = [n for n in names if n in want]
    # Only what the caller may see: every folder's name and its activity
    # stamps went to any signed-in caller, a session and a role held to one
    # space included.
    if who is not None and who is not users.ALL:
        names = [n for n in names if users.may_see(who, n)]
    # Read once for the whole request, and only when a notebook is open on
    # something: with no per-project work to do these are five files nobody
    # asked about.
    nb_revs = bug_revs = test_revs = rule_revs = pend_revs = {}
    if names:
        nb_revs = _cached(STATE / "roadmap.json", roadmap.revisions)
        bug_revs = _cached(STATE / "bugs.json", bugs.revisions)
        test_revs = _cached(STATE / "tests.json", testreg.revisions)
        rule_revs = _cached(STATE / "rules.json", rules.revisions)
        pend_revs = _cached(STATE / "pending.json", pending.revisions)
    revs = {
        # The container itself. A restart invalidates everything a page holds.
        "boot": layout.boot_id(),
        # ...and the build serving this, which a bare-metal update changes
        # under the same run: its service alone is started again.
        "build": build_id(),
        # One file each, so any write through any path moves the token: the
        # CLI's included, which no in-process counter would catch.
        "findings": _mtime(STATE / "findings-log.json"),
        "reports": findings.reports_mtime(),
        # In memory, free to read.
        # The asks waiting on whoever asks, which their tab's title counts;
        # every ask where nobody in particular does (the server itself).
        "phone.asks": len(phone.requests_open() if who is None or who is users.ALL
                          else phone.requests_open(users.uid_of(who), users.is_admin(who))),
        # ...and which they are, and how each stands: what the page re-reads
        # its asks on, since the count alone is the same after one ends and
        # another arrives.
        "phone.reqs": phone.asks_rev(),
        "phone.dev": phone.device_rev(),
        "toolchains": toolchains.job_rev(),
        # Google's image index read ending, landed or not; its start is not
        # news to the tab that asked. The images themselves ride the
        # node and job tokens, which the Emulator tab watches as well.
        "emulator": str(emulator._choices["reads"]),
        # Node and job data never joins the status payload (docs/nodes.md
        # §13): the views that show it watch this and fetch their own.
        "nodes": 0 if NODES_DOWN else nodes.rev(),
        # ...and a heartbeat's numbers alone, which the Nodes page draws and
        # nothing else does.
        "nodes.sample": 0 if NODES_DOWN else nodes.sample_rev(),
        # ...and a node's containers changing by themselves or by a shell:
        # the Containers page re-reads on it.
        "containers": 0 if NODES_DOWN else nodes.ctr_rev(),
        # The chat between accounts, bumped on every message:
        # an open chat re-reads on it rather than every four seconds.
        "chat": chat.rev(),
        # The nginx tab's record and hostnames: a route written from
        # a Docker row, bb or another browser.
        "nginx": nginxproxy.rev(),
        # The VMs page: a record written, or a node's census of them.
        "vms": vms.rev(),
        # The spaces' Kubernetes environments and their deploys: an
        # environment saved, a deploy started or ended. The Kubernetes view
        # re-reads its environments on it.
        "deploy": kube.rev(),
        # A release's APK being looked for and signed: the Signing
        # view follows a look to its end, and the bell's row goes with it.
        "releasesign": releasesign.rev(),
        # A schedule made, changed, run or refused: the Schedules page and a
        # space's Docker view re-read theirs on it (a refused run is no job).
        "schedules": schedules.rev(),
        "jobs": 0 if NODES_DOWN else nodes.jobs_rev(),
        # Who has a session where, and whether it is working: the project
        # rows fetch /api/live when this moves.
        "live": projsessions.live_token(),
        # The asker's own sign-ins as the nodes report them: a sign-in
        # finishing, or one a node says is gone, re-read at once.
        "signins": claudegrant.rev(home_for(uid)) if (uid := users.uid_of(who or {})) else 0,
    }
    # Per project, for the views that are per project.
    for n in names:
        # ...and each account's worktree's, whose builds the tab lists too:
        # a stat per worktree, and a project has a handful.
        wts = WORKTREES / n
        revs[f"dist:{n}"] = max([_mtime(WORKSPACE / n / "dist")]
                                + ([_mtime(d / "dist") for d in wts.iterdir()]
                                   if wts.is_dir() else []))
        # A session may bump while the operator has the tab open, and the
        # policy file moves when they change who may bump. Both are cheap
        # stats; neither shells out to git.
        revs[f"ver:{n}"] = _ver_rev(n)
        # The project's reflog: it moves on every commit, which is what the
        # dev row's "the code has moved since the last build" is derived
        # from. Without it that verdict only refreshed when something else
        # happened to move: a Rebuild button that wakes on the next poll
        # rather than the next time you happen to touch the tab. A stat, not
        # a git call.
        revs[f"git:{n}"] = _git_rev(n)
        # The notebook's six halves. COUNTERS, not mtimes, and that is the
        # whole of why this is not three more stats: each of these panels
        # holds the number it last read, so it can tell somebody else's write
        # from the echo of its own. An mtime cannot, and a redraw a panel did
        # not need detaches the send box or the half-typed row under the
        # finger that opened it. testreg is the sharpest case: describing ONE
        # test deliberately does not move its counter, where writing the file
        # obviously moves its mtime.
        #
        # The memories are the one thing here that is not a file in the state
        # directory: they are files in an ACCOUNT's home, so that stamp is a
        # glob of one directory. Which is what `projects` is for: one open
        # notebook's worth rather than the whole share's, every second and a
        # half. home_for is memoised, so none of this shells out.
        revs[f"roadmap:{n}"] = (nb_revs.get(n) or {}).get("roadmap", 0)
        revs[f"bug:{n}"] = bug_revs.get(n, 0)
        revs[f"tests:{n}"] = test_revs.get(n, 0)
        revs[f"rules:{n}"] = rule_revs.get(n, rules.EMPTY_REV)
        revs[f"pending:{n}"] = pend_revs.get(n, 0)
        # The wiki's reflog, which every commit and pull moves: a stat.
        revs[f"wiki:{n}"] = wiki.rev(n)
        if who is not None:
            revs[f"mem:{n}"] = memory.census(
                n, home=home_for(users.uid_of(who)))["rev"]
    revs["vpolicy"] = _mtime(STATE / "versions.json")
    revs["prefs"] = _mtime(STATE / "claude-prefs.json")
    # The Settings tab's store: a save has to reach the next poll, and
    # the payload is rebuilt only when something in this list moves.
    revs["settings"] = _mtime(STATE / "settings.json")
    # The dev-instance job and its files. In-memory counter plus mtimes, so
    # the poll never spawns docker.
    revs["devapp"] = devapp.job_rev()
    return revs


# Who has polled lately, in memory: presence, not a record. See chat.online.
_polls = {}
# ...and when each account's last-seen was last written to its record: at
# most every ten minutes while it polls, so chat can say when somebody was
# last here across a restart, without rewriting the file that holds the
# password hashes four times a minute per open browser.
_seen_written = {}
SEEN_WRITE_S = 600

# The setting every signed-in page draws from: the first-run page's.
PAGE_SETTINGS = ("setup_done",)


def _settings_for(who):
    """The status read's `settings`: every setting with the tunnel's and
    the certificate's state for an account that reads the controller, as
    /api/tls asks; for anybody else the few the page draws from
    (PAGE_SETTINGS), and the tunnel's hostname for who may enroll a node,
    whose dialog offers it."""
    full = settings.payload()
    if not users.may(who, "controller-read"):
        return full | {"tunnel": tunnel.status(), "tls": tls.status(settings.get)}
    keys = PAGE_SETTINGS + (("tunnel_host",) if who and not users.may_instance(who, "nodes-write", "") else ())
    return {"settings": {k: full["settings"][k] for k in keys if k in full["settings"]}, "meta": {}}


def snapshot(who):
    """The status read: every node row it asks for read once (nodes.held)."""
    with nodes.held():
        return _snapshot(who)


def _snapshot(who):
    if who and who.get("name") and users.uid_of(who):
        _polls[who["name"]] = time.time()
        if _polls[who["name"]] - _seen_written.get(who["name"], 0) > SEEN_WRITE_S:
            _seen_written[who["name"]] = _polls[who["name"]]
            users.touch(who["name"])
    with timing.timed("status:projects"):
        ps = project_list(who)
    # Sessions this account has any business seeing: its own shells, and
    # anything on a project it was given. Filtered here for the same reason
    # the project list is (roadmap #22): a member restricted to one project
    # could otherwise read every other project's name off the session list,
    # which is exactly what hiding the projects was for. An account that sees
    # everything sees the unowned ones too: terminals opened before accounts,
    # or by something that is not a browser.
    mine, seen = users.uid_of(who), {p["name"] for p in ps}
    # Judged by what the node calls it: the owner's node sessions are shown
    # bare (node_tmux_sessions), and by the bare name they read as unowned,
    # so every account on that project listed the owner's Claude as its own.
    with timing.timed("status:sessions"):
        every = tmux_sessions(kept=True) + node_tmux_sessions()
        sessions = [s for s in every
                    if _session_visible(s.get("node_name") or s["name"], mine, seen, users.sees_all(who))]
    with timing.timed("status:signin"):
        login = signin.state(mine)
    # Each shell's git context, resolved here where WORKSPACE is known: the
    # git/GitHub command cards ghost against the directory the active shell
    # is actually in, and matching a cwd to a project is this server's
    # knowledge, not something the page should re-derive from path strings.
    by_name = {p["name"]: p for p in ps}
    for s in sessions:
        cwd = s.get("cwd", "")
        top = cwd[len(str(WORKSPACE)) + 1:].split("/")[0] \
            if cwd.startswith(str(WORKSPACE) + "/") else ""
        p = by_name.get(top)
        s["git"] = bool(p and p["git_ok"])
        s["github"] = bool(p and p.get("github"))
    attention, bell_hidden = _tpart("status:attention", lambda: _attention(who))
    return {
        "host": os.uname().nodename,
        # The host is the product's own name (an ordinary box's container,
        # aerie-workshop beside the title Aerie Workshop): the page does not
        # say it beside the title a second time.
        "host_is_name": _host_is_name(os.uname().nodename),
        "uptime": uptime(),
        # The zone this controller's clock keeps (TZ, its environment's): the
        # hours a schedule's timetable and the update window are read in,
        # named where they are set, while every time shown is the person's
        # own.
        "clock_tz": os.environ.get("TZ") or time.strftime("%Z"),
        # How many phone requests are waiting on the operator. A count and not
        # the requests themselves: this rides on every poll, and it exists so
        # the Phone tab knows when to go and fetch the real thing. Reading it
        # is a length() on a list in memory: no adb, nothing to pay for.
        "phone_asks": _tpart("status:phone_asks", lambda: len(phone.requests_open(users.uid_of(who), users.is_admin(who)))),
        # The invitations to a project waiting on this account, for its bell
        # (membership.py): Accept and Decline are answered there.
        "invites": _tpart("status:invites", lambda: membership.mine(who)),
        # A project this account sees whose main branch's newest CI run
        # failed (ciwatch.red): a bell row while it is true.
        "ci_red": _tpart("status:ci_red", lambda: bellseen.filter_rows(
            users.uid_of(who), ciwatch.red([p["name"] for p in ps]))[0]),
        # A file changed on two synced copies at once (wssync.py): the
        # copy kept beside it, listed until it is deleted.
        "sync_conflicts": _tpart("status:sync_conflicts", lambda: wssync.conflicts(lambda p: users.may_see(who, p))),
        # What is pinned in the bell about nodes (an agent behind, or from
        # another window), computed here on every poll so an alert clears
        # the moment it stops being true; nothing is stored to dismiss.
        "attention": attention,
        # ...and this account's own standing notice to add a second factor,
        # kept out of `attention`, whose rows are the nodes' and
        # carry what the companion app reads off them.
        "two_factor_due": _tpart("status:two_factor", lambda: _two_factor_due(who)),
        # How many of them this account has put away, for the drawer's
        # "show them again".
        "bell_hidden": bell_hidden,
        # The latest of this account's history, under Recent in the drawer.
        "recent": _tpart("status:recent", lambda: notices.recent(users.uid_of(who))),
        # Claude Code per node against the latest known, for the Nodes
        # tab's section.

        # Whether there is a daemon behind any of the Docker controls, and if
        # not, the sentence saying why. Memoised in devapp, because answering
        # it properly is a subprocess: this rides the poll, and the poll is the
        # page's heartbeat. Every Docker button on the page reads this one
        # answer rather than each finding out by failing.
        "docker": _tpart("status:docker", lambda: devapp.available_default()),
        # An administrator's, as the Logs section that reads it is: it
        # walks the log directory and the CI tree, which a session's poll
        # has no use for and every poll would pay.
        "logs": _tpart("status:logs", lambda: logs.payload() if users.is_admin(who) else None),
        "idle": _tpart("status:idle", lambda: idle.payload()),
        # Which run of the container this is. The page stamps it into the URL
        # of every Claude terminal it opens, so bb-tty can tell a request made
        # now from one a browser carried across a restart.
        "boot": layout.boot_id(),
        "image": _tpart("status:image", lambda: image_stamp()),
        # A bare-metal install's release against the newest,
        # with its own node for the Update press; {} on a container install.
        "release": _tpart("status:release", lambda: (dict(releasecheck.status(), node=_own_node_id(), os=_own_os(), host=_own_host(),
                                                           updating=nodes.update_at_work(_own_node_id()))
                                                      if BARE_METAL else {})),
        # ...and whether its start is held, with why.
        "held": held.status(),
        # ...and what a stick's prepared configuration did, an
        # administrator's to read on the Nodes page.
        "firstboot": firstboot.view((nodes.node(_own_node_id() or "") or {}).get("reported")) if BARE_METAL and users.is_admin(who) else None,
        # ...and each update check's cadence and last run, for
        # Controller settings' Update checks.
        "checks": _tpart("status:checks", checks.view) if users.is_admin(who) else None,
        "count": count.view() if users.is_admin(who) else None,
        "catalog_mirror": catalogmirror.held() if users.is_admin(who) else None,
        # When the catalog's index in use was made and read, said beside it.
        "catalog_index": catalogindex.said(settings.get("catalog_url") or None) if users.is_admin(who) else None,
        # The coding agents a session may run, the shipped and the ones
        # installed packs bring: the page's whole table, sent with the page
        # and again here, where a pack added or gone since changes it.
        "agents_table": agents.page_table(),
        # ...and where this controller went, when it moved:
        # the page is read-only then and says so.
        "moved_to": move.moved_to(),
        "projects": ps,
        # Every project this account sees, one with no repository in
        # it too: the Projects page draws each as one card, from this.
        "repos": _tpart("status:repos", lambda: _project_cards(who, ps)),
        "sessions": sessions,
        # The agent slots handed to this account's starts in the last
        # seconds, not in the rows yet: each of its pages draws them taken.
        "slot_holds": slot_holds(users.uid_of(who)),
        # Every node with a runner on it: the Runner card is a view of these
        # and nothing else, since CI left this container (phase 7). Read from
        # the census, which already carries it.
        "node_runners": _tpart("status:node_runners", lambda: _runners_for(who)),
        "reports": _tpart("status:reports", lambda: findings.mounted()),
        "reports_mtime": _tpart("status:reports_mtime", lambda: findings.reports_mtime()),
        # Where the findings no space could be given came from: each a
        # fragment of a path, so empty for a session, which must never see
        # one from outside its space. Read after counts(), which fills it
        # (the parse is cached, so asking twice costs the filter alone).
        "findings_heads": _tpart("status:findings_heads",
                                 lambda: [] if (who or {}).get("session") else (findings.counts(ps), findings.heads())[1]),
        # ...and whether there is a readable report at all, which is what the
        # Static analysis button and the Analysis tab ghost on.
        "reports_ok": _tpart("status:reports_ok", lambda: (findings.counts(ps), findings.reports_ok())[1]),
        # ...and when each report was written, so one left behind by a failed
        # scanner is visible rather than silently counted as current.
        "reports_ages": _tpart("status:reports_ages", lambda: findings.reports_ages()),
        "doctor": _tpart("status:doctor", lambda: doctor.payload()),
        # Which nodes report this account signed in to Claude, and the
        # sign-in of theirs that is running, if one is.
        "claude_auth": _tpart("status:claude_auth", lambda: claude_auth(home_for(users.uid_of(who)))),
        # The asker's key store: whether it is under a
        # key of their own and shut, so the page asks for it before a
        # terminal opens and the Git view says why a push would wait.
        "store": unlocks.status(users.uid_of(who)) if users.uid_of(who) else {},
        # ...and the other coding agents' the same way.
        "agent_auth": _tpart("status:agent_auth", lambda: agent_auth(home_for(users.uid_of(who)))),
        "signin": login,
        # A clone or a first push runs in the background now, so the card can
        # say what it is doing without the dialog being open.
        # The clone or link in flight, for whoever may start one: it
        # names a project the account may not have been given, and its
        # buttons are that account's.
        "project_job": _tpart("status:project_job", lambda: {} if users.may(who, "create") else projects.job()),
        # The code maps being built for new projects, and the ones that just
        # finished: the row says "mapping the code" and then how many files.
        "mapping": _tpart("status:mapping", lambda: mapping.payload()),
        "max_tabs": layout.max_tabs(),
        # Everything the Settings tab edits, with where each value came from,
        # for who reads the controller.
        "settings": _tpart("status:settings", lambda: _settings_for(who)),
        # The features this install switched off, {feature: why}: each
        # draws its controls dead with the sentence under them.
        "off": featuresoff.sentences(),
        # ...and where the controller keeps what grows, an administrator's.
        "paths": _tpart("status:paths", lambda: {} if users.may(who, "admin") else paths.view()),
        # ...and what would stop it if it ran out, for Controller settings'
        # card: the free space under /config and the spaces, the database's
        # size, and the nodes online of enrolled.
        "controller": _tpart("status:controller", lambda: {} if users.may(who, "controller-read")
                             else paths.room() | {"nodes": home.node_counts()}),
        # The command list is built from the table above rather than spelled out
        # again in the page, so a command added here appears as a button and one
        # removed cannot leave a button that posts a name the server rejects.
        # The Commands panel: the Linux and git lists, the pins and the
        # operator's own lists.
        **macros.cards(),
        # The open tabs, so a phone picks up the desktop's layout rather than
        # starting from scratch. Carried in the status poll because it is small
        # and every client is already asking for that every 15s. THIS
        # account's: the strip follows the person to any browser they sign in
        # on, and stops following them to somebody else's (roadmap #25).
        "layout": _tpart("status:layout", lambda: layout.load_layout(users.uid_of(who))),
        # Who this is, so the page can name a shell session the way bb-tty
        # will (index.html's myTmux). Not a secret: it is this account's own
        # id, and it is already the key to everything the page saves.
        "uid": users.uid_of(who),
        # What this account's shell sessions are named with, or "" for the
        # owner, who keeps the bare names (users.tmux_prefix says why). The
        # page has to agree with bb-tty about this exactly, or a tab addresses
        # a session that was never created under that name.
        "tmux_prefix": users.tmux_prefix(who),
        # What this account may do, by capability rather than by role: the
        # page should never branch on "is this a user", because the answer to
        # "may I" is the thing that moves and the role is only how it is
        # decided today. Every one of these is refused again on the server;
        # this is what stops a dead control being drawn, not what stops the
        # action (roadmap #27).
        # Whether any node has what the Emulator tab needs, and why not: the
        # Tools card ghosts its button on this.
        "emulator": {"ready": False, "why": "the node store did not open"} if NODES_DOWN
                    else emulator.ready(),
        "can": {name: not users.may(who, name) for name in
                ("terminal", "terminal-any", "docker-write", "vms-write", "deploy", "toolchains-write", "curate", "configure", "git-auth", "admin",
                 # The CI runner tab, a job run and a project's node, by
                 # grant: the Tools card hides CI runner on it.
                 "runner", "runner-read", "jobs", "node",
                 # ...and what a space's card and the dialogs offer (step 4):
                 # drawn from the same grants the server refuses on.
                 "lock", "rename", "trash", "version", "create", "command-pin",
                 # ...and a machine's logs, which a node's row does not offer
                 # without the grant.
                 "debug",
                 # ...and Controller settings' own writes (deleting a bug
                 # report among them), for a reader who may not.
                 "controller")}
               # ...and what other projects a session may read: the owner's
               # alone, whatever the grants say.
               | {"reads": (who or {}).get("role") == "owner",
                  # ...and a new node or VM, Nodes Write on every node, which
                  # the Machines header's two buttons are drawn on.
                  "nodes-new": bool(who) and not users.may_instance(who, "nodes-write", ""),
                  # ...and maintenance mode, the owner's alone, a session of
                  # theirs counting as them.
                  "maintenance": users.is_owner(who)},
        # ...and, for the page-wide ones a bar offers, the server's own
        # refusal, which is said under the dead control.
        "can_why": {name: users.may(who, name) for name in ("create", "trash")},
        # Each area's level anywhere, so the page hides a tab
        # whose area this account may not read: "", read or write.
        "areas": {a: ("write" if users.is_admin(who or {}) or (who or {}).get("session")
                      else roles.level_of(who or {}, a)) for a in roles.AREA_KEYS},
        # Projects whose Claude session belongs to somebody else, by NAME:
        # "alice has a session on this" is the whole value of the record, and
        # a bare refusal would tell you nothing you could act on. Only for
        # projects this account can see, and never their own, which is not
        # held against them (roadmap #26).
        # Who has a Claude session on each project: AerieOS account names,
        # everybody including the asker. More than one may (roadmap #24), each
        # in a worktree of their own, so this is a list and it is information
        # rather than a refusal: the row says who is here and nothing is
        # grayed for it. The page decides how to word "you and alice".
        # claude_with; which of them are working on a prompt right now, for
        # the dot beside each name, claude_busy; which
        # are on Claude Code's permission prompt, claude_asking; and
        # one row per account per node, claude_where, for the project row's
        # list: which machine each session is on. Every account's sessions
        # on the projects this account sees, as /api/live gives them.
        **projsessions.maps(every, seen),
        # This account's own name, so the row can say "you and alice" rather
        # than reading your own name back at you.
        "me": (who or {}).get("name", ""),
        # ...and whether it administers this controller, so the page can word
        # an empty Projects card for a user with nothing granted rather than
        # telling them the share is not mounted (16 Sep).
        "admin": bool(who) and users.is_admin(who),
        # A controller installed bare metal: its own machine is the
        # first node, which the setup page shows being set up.
        "bare_metal": BARE_METAL,
        # ...and its own machine's node when it has one, which
        # the rail's This machine is drawn for.
        "own_node": _own_node_id() if BARE_METAL else "",
        # Whether this account's commits would carry an author: the Claude
        # button ghosts on this, naming the Profile, before bb-tty refuses.
        "git_ready": users.git_ready(who) if users.uid_of(who) else True,
        # The chat panel's headline: who is here, and what has arrived since
        # this account last looked. The messages themselves are fetched when
        # the panel is open. This rides the poll because it is small and it
        # is what decides whether the button wears a dot.
        "chat": _chat_summary(who, ps),
        # This account's color scheme, for a browser that has none stored.
        # index.html's adoptTheme says why localStorage still outranks it.
        "theme": users.prefs(who).get("theme", ""),
        # ...and its time zone: its dates on every browser that
        # picked none of its own, and its quiet windows on the bell.
        "tz": users.prefs(who).get("tz", ""),
        "mode": users.prefs(who).get("mode", ""),
        "motion": users.prefs(who).get("motion", ""),
        # ...and its terminals' look, which the page applies.
        "term_look": users.prefs(who).get("term") or {},
        # Whether this account has read the getting-started guide, and
        # which image's changelog it acknowledged: the welcome panel opens
        # itself once for each (the guide on a first sign-in, the changelog
        # once per image update), and these are what make it once.
        "welcome": {"seen": bool(users.prefs(who).get("welcome_seen")),
                    "image_seen": str(users.prefs(who).get("image_seen") or "")},
        # ...and the pages it has toured, and whether it skips the tour.
        "tour": {"seen": [str(k) for k in users.prefs(who).get("tour_seen") or []][:64],
                 "off": users.prefs(who).get("tour_off") is True},
    }


# Every route of the JSON API and everything the dispatcher holds about it,
# one record a route: a fact about a route is written here and nowhere else,
# and the tables under the record are read off it. The order is the order
# routes are matched in, each method's own, a GET and a POST alike against
# the path without its query. A prefix route takes every path it prefixes,
# so a longer path sits before a shorter one that would take it
# ("/api/artifacts" before "/api/artifact"); auth.mjs fails on one an
# earlier route takes. The doors before these (setup, login, the agent,
# health, the terminal proxy, the page and its scripts) stay in _get and
# _post, in front of the credential check.
#
# method, how, path, handler: how is "exact", "prefix" or "door", and the
#   handler is the method that answers, which carries its own refusals.
#   A door is a POST that _post answers itself ahead of the matched
#   routes: it is here for what is held about it, and none of the tables of
#   routes, gates or sessions has it.
#
# gate: what the route asks of its caller, held by the dispatcher before the
#   handler runs. A route that names none is not served, and
#   test/auth.mjs fails on one, so a new route cannot be reached until
#   somebody has said who may reach it. Past being signed in, which _get and
#   _post hold for every route:
#     ("owner", words)   the owner's alone, never a session's
#     ("admin", words)   an administrator's (the owner among them), never a
#                        session's: six handlers each wrote it out
#     ("person", words)  anybody's own sign-in, never a session's token
#     ("handler", NAME, ...)
#                        the handler holds its own, as it reads the request
#                        (which space, which node, which action), and the
#                        names say everything it asks: a permission, `space`
#                        for a space the account sees, `node:` and
#                        `instance:` for a permission asked of one node or
#                        one cluster, `seen` and `open` where it refuses
#                        nobody signed in. scripts/lib/routegates.py derives
#                        them from the handler's own checks and
#                        unit/test_route_gates.py holds this column to that,
#                        so who may reach a route is read here, and a route
#                        that asks nothing is seen here.
#   The words are what the refusal says, as the handler said it.
#
# session: whether a session's token reaches the route, which it does where
#   this says so and nowhere else (now,
#   and whole). A coding agent's session is not a person with fewer rights:
#   it is another kind of caller, refused by the dispatcher on every route
#   but these, which are the ones its own verbs and hooks call (each was
#   found by its client: `aerie`, scripts/lib, bb-tty, the hooks). Until the
#   dispatcher held this a session was role `user` with its person's id, and
#   each handler that was a person's alone had to remember to say so: about
#   190 tests, and the ones nobody wrote served a session the account list,
#   its person's chat and layout, and the controller's settings in the
#   status read. A route that says True still holds its own scope (which
#   space, which action, which dial); a route that says nothing cannot be
#   reached by a session whatever its handler forgot. A unit test
#   (unit/test_session_routes.py) holds that every path a session-side
#   client names is a session's; test/auth.mjs walks every route with a
#   session's token.
#   What a session reads: its briefing, its space's CI, design and wiki, its
#   containers and VMs, its jobs and the nodes they run on, its person's
#   memories and conversations on the space, the
#   catalog's search, and the diagnostics a grant allows. What it does: the
#   relayed verbs (roadmap, bugs, rules, tests, git and the rest go through
#   /api/v1/bb), the hooks, the terminal's grant and the sign-in check a
#   node runs for it, its notebook's writes under the space's dials, its
#   containers, VMs, jobs and git host, and what it asks a person for: a
#   phone, root, a container, a signed build, a release, a tool pack, the
#   diagnostics.
#   A tuple in place of True is the actions that are a session's where only
#   some of the route's are, held by the dispatcher once the request's body
#   is read, so the handler below it is asked for one of these or not at
#   all. A session's route with no tuple holds its own actions, where which
#   one is allowed turns on more than its name (the space's dials, whose
#   container it is).
#
# instead: what a session is told. On a route that is not a session's, what
#   it does instead, said with the refusal where there is a verb for it: the
#   words each of these handlers used to answer a session with itself. A
#   route whose gate is a person's or the owner's says that gate's own
#   words, which were written for a session too. On a route with a tuple of
#   actions, what the refusal of any other action says, in the handler's
#   own words.
#
# streamed: a POST whose body is streamed, which is each of the doors. None
#   is a session's, and _post refuses a session before any is read.
#
# max_body: the most a POST's body may be, where MAX_BODY is too small for
#   what the route takes.
#
# own_write: a write to the notebook or the settings, which the sessions are
#   told of on their next prompt (SEEN_HALVES). _post holds its reply until
#   the write is recorded, and a session's own write is marked seen as it
#   lands (session_mark_own). Asked of the request's path, as a prefix.
#
# needs_repo: a route that a project with no repository has nothing
#   behind, its notebook's and its tree's: refused with why rather than read
#   off a folder that holds neither (_work_refused). Asked by path, so a
#   path's GET and POST say the same.
#
# quiet: a POST that changes nothing a person reads the audit for,
#  and is left out of it: a notebook's presence beat every fifteen
#   seconds, and a session's hooks keeping their own books on every edit,
#   prompt and turn. They were most of the audit's rows, 5,760 a day for one
#   open notebook, and pushed real history out of the 200,000 kept. True for
#   the whole route, or the one field of the request the route's handler
#   reads its word from (a hook's kind, the phone's action) with the words
#   left out, and no other field is looked at; a hook's asked and
#   started are kept, since each says something to people, and so is an
#   ask's asking and answering, where the outcome a waiting session reads
#   every second is not (an hour of waiting was 3,600 rows). Asked of
#   the request's path, whole.
#
# asks: on a route the dispatcher gates (the owner's, an administrator's, a
#   person's), what its handler asks of that person besides: the same names
#   a handler gate carries, derived the same way and held to the handler by
#   the same test. Empty where the dispatcher's gate is all there is.
#
# callers: who a route is for, where that cannot be read off the code: the
#   page, a session's command, the phone app, the editor and the Windows
#   companion each name the paths they call, and docs/api.md prints who was
#   found for each (tools/api-doc.py). A route none of them names says here
#   who it is for (`page` for an address the server hands the page whole,
#   `public` for one a person's own script calls), and one that says nobody
#   fails aerie lint: every route is somebody's.
Route = collections.namedtuple(
    "Route", "method how path handler gate session instead streamed max_body own_write needs_repo quiet asks callers",
    defaults=(None, False, "", False, None, False, False, False, (), ()))
ROUTES = (
    Route("GET", "prefix", "/api/revs", "_get_revs", ("handler", "seen")),
    Route("GET", "exact", "/api/live", "_get_live", ("handler", "seen")),
    # A space's Discord server is no longer connected: the aerie command of an
    # earlier release still asks, and is told so rather than not found.
    Route("POST", "exact", "/api/discord", "_discord_gone", ("handler", "seen"), session=True, callers=("session",)),
    Route("GET", "exact", "/api/audit", "_get_audit", ("handler", "controller-read")),
    Route("GET", "prefix", "/api/trace", "_get_trace", ("handler", "admin"), session=True),
    Route("GET", "prefix", "/api/status", "_get_status", ("handler", "seen")),
    Route("GET", "exact", "/api/reset", "_get_reset", ("handler", "controller-read")),
    Route("GET", "exact", "/api/move", "_get_move", ("admin", "moving the controller is an administrator's"), asks=("owner",)),
    Route("GET", "exact", "/api/move-bundle", "_get_move_bundle", ("owner", "the move bundle is its owner's")),
    Route("GET", "exact", "/api/move-backup", "_get_move_backup", ("owner", "the controller's backup is its owner's")),
    Route("GET", "exact", "/api/backup", "_get_backup", ("admin", "the backup is an administrator's"), asks=("owner",)),
    Route("GET", "exact", "/api/backup-file", "_get_backup_file", ("owner", "a backup's download is the owner's")),
    Route("GET", "prefix", "/api/findings", "_get_findings", ("handler", "seen"),
          instead="a session reads its space's findings with aerie findings", needs_repo=True),
    Route("GET", "prefix", "/api/profile", "_profile", ("handler", "own", "admin", "node", "space")),
    Route("GET", "prefix", "/api/transcripts", "_get_transcripts", ("handler", "own", "space"), session=True),
    Route("GET", "prefix", "/api/snapshots", "_get_snapshots", ("person", "a space's snapshots are the operator's"),
          needs_repo=True, asks=("settings", "space")),
    Route("GET", "prefix", "/api/transcript", "_get_transcript", ("handler", "own", "space"), session=True),
    Route("GET", "exact", "/api/last", "_get_last", ("handler", "own")),
    Route("GET", "prefix", "/api/git", "_get_git", ("handler", "space"),
          instead="a session reads its repository with aerie git and git itself", needs_repo=True),
    Route("GET", "exact", "/api/forge-access", "_get_forge_access", ("handler", "space"),
          instead="a session reads what it may do on the git host with aerie forge whoami", needs_repo=True),
    Route("GET", "prefix", "/api/project-sessions", "_get_project_sessions", ("handler", "settings", "space")),
    Route("GET", "prefix", "/api/changelog", "_get_changelog", ("handler", "space"),
          instead="a session reads its space's changelog in the tree and adds to it with aerie changelog add",
          needs_repo=True),
    Route("GET", "prefix", "/api/version", "_get_version", ("handler", "space"),
          instead="a session reads and moves its space's version with aerie version", needs_repo=True),
    Route("GET", "prefix", "/api/tls", "_get_tls", ("handler", "controller-read")),
    Route("GET", "prefix", "/api/artifacts", "_get_artifacts", ("handler", "space"), needs_repo=True),
    Route("GET", "prefix", "/api/artifact", "_get_artifact", ("handler", "space"), needs_repo=True),
    Route("GET", "prefix", "/api/signing-backup", "_get_signing_backup", ("handler", "space", "signing")),
    Route("GET", "prefix", "/api/node-busy", "_get_node_busy", ("handler", "space"), session=True),
    Route("GET", "prefix", "/api/meta", "_get_meta", ("handler", "seen"), session=True),
    Route("GET", "prefix", "/api/welcome", "_get_welcome", ("handler", "seen")),
    Route("GET", "prefix", "/api/source", "_get_source", ("person", "a session has the tree already"), asks=("space",)),
    Route("GET", "prefix", "/logs/download", "_get_logs_download", ("handler", "controller-read")),
    Route("GET", "prefix", "/api/phone/wait", "_get_phone_wait", ("handler", "admin")),
    Route("GET", "prefix", "/api/phone", "_get_phone", ("handler", "admin", "node", "space"), session=True),
    Route("GET", "prefix", "/api/toolchains", "_get_toolchains", ("handler", "node:read", "admin", "node", "space"),
          instead="a session reads its node's toolchains with aerie toolchains"),
    Route("GET", "prefix", "/api/agents", "_get_agents", ("handler", "node:read", "admin", "node", "space")),
    Route("GET", "prefix", "/api/emulator", "_get_emulator", ("handler", "node:read", "admin", "node", "space")),
    Route("GET", "prefix", "/api/roles", "_get_roles", ("handler", "admin", "space")),
    Route("GET", "prefix", "/api/users", "_get_users", ("handler", "admin", "space")),
    Route("GET", "prefix", "/api/nginx", "_get_nginx", ("handler", "admin", "node:configure", "node:configure-read", "node:nodes-read")),
    Route("GET", "exact", "/api/scanners", "_get_scanners", ("person", "a node's scanners are a person's"),
          asks=("admin", "node:configure", "node:configure-read", "node:nodes-read", "instance:configure")),
    Route("GET", "exact", "/api/router", "_get_router", ("person", "a node's router is a person's"),
          asks=("node:configure", "node:configure-read", "node:nodes-read", "space")),
    Route("GET", "exact", "/api/router-key", "_get_router_key", ("handler", "space", "work"), session=True),
    Route("GET", "prefix", "/api/storage", "_get_storage", ("handler", "admin")),
    Route("GET", "prefix", "/api/history", "_get_history", ("handler", "node:nodes-read")),
    Route("GET", "exact", "/api/schedules", "_get_schedules", ("handler", "schedules-read", "schedules"),
          instead="schedules are a person's: a session has no say in them"),
    Route("GET", "exact", "/api/extmounts", "_get_extmounts", ("admin", "the machine's other disks and shares are an administrator's")),
    Route("GET", "exact", "/api/nasapps", "_get_nasapps", ("handler", "docker-write", "node:read", "admin", "node", "space")),
    Route("GET", "prefix", "/api/catalog", "_get_catalog", ("handler", "toolchains-write"), session=True),
    Route("GET", "prefix", "/api/library", "_get_library", ("handler", "node:read", "admin", "node", "space", "toolchains-write", "docker-write", "node:configure", "work", "node:toolchains-write", "curate"),
          instead="a session finds a tool pack with aerie tool search and asks for one with aerie tool install"),
    Route("GET", "prefix", "/api/pack-icon", "_get_pack_icon", ("handler", "seen"), callers=("page",)),
    Route("GET", "exact", "/api/storebackups", "_get_storebackups", ("admin", "the machine's backups are an administrator's")),
    Route("GET", "exact", "/api/root-hooks", "_get_root_hooks", ("handler", "controller-read")),
    Route("GET", "exact", "/api/connections", "_get_connections", ("handler", "controller-read")),
    Route("GET", "exact", "/api/clusters", "_get_clusters", ("handler", "clusters-read", "instance:clusters-read", "instance:clusters", "node:configure")),
    Route("GET", "exact", "/api/deploy", "_get_deploy", ("handler", "space", "deploy-read", "instance:clusters-read", "clusters-read", "settings", "write", "unlocked", "deploy")),
    Route("GET", "exact", "/api/kubernetes", "_get_kubernetes", ("handler", "space", "deploy-read")),
    Route("GET", "exact", "/api/old-compose", "_get_old_compose", ("handler", "admin")),
    Route("GET", "prefix", "/api/v1/nodes", "_get_nodes", ("handler", "admin", "node", "space", "instance:nodes-write", "instance:runner"), session=True),
    Route("GET", "prefix", "/api/v1/jobs", "_get_jobs", ("handler", "admin", "space", "debug", "node:jobs", "work"), session=True),
    Route("GET", "prefix", "/api/home", "_get_home", ("handler", "admin", "space", "clusters-read", "instance:clusters-read")),
    Route("GET", "prefix", "/api/apps", "_get_apps", ("handler", "open")),
    Route("GET", "prefix", "/api/notices", "_get_notices", ("handler", "own")),
    Route("GET", "prefix", "/api/help", "_get_help", ("handler", "open"),
          instead="a session reads AerieOS's docs with aerie help"),
    Route("GET", "prefix", "/api/skills", "_get_skills", ("handler", "node:read", "admin", "node", "space")),
    Route("GET", "prefix", "/api/docker", "_get_docker", ("handler", "space", "read", "node:read", "admin", "node", "containers-read"), session=True),
    Route("GET", "exact", "/api/vms", "_get_vms", ("handler", "space", "admin", "instance:nodes-write"), session=True),
    Route("GET", "exact", "/api/node-files", "_get_node_files", ("handler", "admin")),
    Route("GET", "exact", "/api/node-files/read", "_get_node_files_read", ("handler", "admin")),
    Route("GET", "prefix", "/api/project-job", "_get_project_job", ("handler", "create")),
    Route("GET", "prefix", "/api/trash", "_get_trash", ("handler", "trash", "trash-any")),
    Route("GET", "prefix", "/api/claude-now", "_get_claude_now", ("handler", "space")),
    Route("GET", "prefix", "/api/roadmap", "_get_todo", ("handler", "space"),
          instead="a session reads its space's roadmap with aerie roadmap", needs_repo=True),
    # The GET of the rules is let through all the same (_work_refused): the
    # global ones hold there and a session reads them.
    Route("GET", "prefix", "/api/rules", "_get_rules", ("handler", "space", "admin"), instead="a session reads its rules with aerie rules",
          needs_repo=True),
    Route("GET", "prefix", "/api/global-rules", "_get_global_rules", ("handler", "open")),
    Route("GET", "prefix", "/api/preamble", "_get_preamble", ("handler", "space"),
          instead="a session reads its briefing with aerie preamble"),
    Route("GET", "prefix", "/api/brief", "_get_brief", ("handler", "space"), session=True, needs_repo=True),
    Route("GET", "prefix", "/api/design", "_get_design", ("handler", "space"), session=True, needs_repo=True),
    Route("GET", "prefix", "/api/wiki-export", "_get_wiki_export", ("handler", "space")),
    Route("GET", "prefix", "/api/wiki", "_get_wiki", ("handler", "space"), session=True, needs_repo=True),
    Route("GET", "exact", "/api/notebook-history", "_get_notebook_history", ("handler", "space"), needs_repo=True),
    Route("GET", "prefix", "/api/ci-runs", "_get_ci_runs", ("handler", "space"), session=True),
    Route("GET", "prefix", "/api/ci-watch", "_get_ci_watch", ("handler", "space")),
    Route("GET", "prefix", "/api/codebase", "_get_codebase", ("handler", "space")),
    Route("GET", "prefix", "/api/pending", "_get_pending", ("handler", "space"),
          instead="a session reads what it has waiting with aerie roadmap pending"),
    Route("GET", "prefix", "/api/memory", "_get_memory", ("handler", "space"), session=True, needs_repo=True),
    Route("GET", "prefix", "/api/tests", "_get_tests", ("handler", "space"),
          instead="a session reads and runs its space's tests with aerie tests", needs_repo=True),
    Route("GET", "prefix", "/api/bugs", "_get_bugs", ("handler", "space"),
          instead="a session reads its space's bugs with aerie bug", needs_repo=True),
    Route("GET", "prefix", "/api/pubkeys", "_get_pubkeys", ("handler", "create")),
    # The POSTs whose bodies are streamed, each with a door of its own in _post
    # ahead of the routes below, in the order it asks them.
    Route("POST", "door", "/api/upload-archive", "_upload_archive", ("handler", "create"), streamed=True),
    Route("POST", "door", "/api/vms-iso-upload", "_vms_iso_upload", ("handler", "vms-write"), streamed=True),
    Route("POST", "door", "/api/move-land", "_move_land", ("handler", "owner"), streamed=True),
    Route("POST", "door", "/api/node-files/upload", "_node_files_upload", ("handler", "admin"), streamed=True),
    Route("POST", "prefix", "/api/v1/nodes", "_nodes", ("handler", "instance:runner", "instance:nodes-write")),
    Route("POST", "prefix", "/api/v1/jobs", "_jobs", ("handler", "space", "admin", "jobs", "node:jobs", "work"), session=("cancel", "tests"),
          instead="a session runs aerie run, build, test and emu where it is, on its space's node; a job would run "
                  "outside the session's view, so a session cannot queue one (its suites on the space's test node are asked for)"),
    # A records file rides in the body (aerie bug add --from FILE): bbrelay
    # holds it to a megabyte of text, which is more than that as JSON.
    Route("POST", "exact", "/api/v1/bb", "_bb_relay", ("handler", "bb"), session=True, max_body=2 * 1024 * 1024),
    Route("POST", "exact", "/api/v1/claude-login", "_claude_login", ("handler", "seen"), session=True),
    Route("POST", "exact", "/api/v1/hook", "_hook", ("handler", "seen"), session=True,
          quiet=("kind", ("note", "seen", "asking", "guards", "recall", "alive", "turn", "turn-done"))),
    Route("POST", "exact", "/api/v1/tty-grant", "_tty_grant", ("handler", "admin", "write", "terminal", "vms-write", "claude", "terminal-any", "own"), session=True),
    Route("POST", "prefix", "/api/lock", "_lock", ("handler", "space", "admin")),
    Route("POST", "prefix", "/api/archive", "_archive", ("handler", "space")),
    Route("POST", "prefix", "/api/repos", "_repos", ("handler", "admin", "create", "node", "space", "unlocked", "node:node")),
    # NOT /api/pin, which is the command pin and has been since long before
    # this: startswith() means a route added above it silently takes every
    # path it prefixes, and both handlers were called _pin, so the later
    # definition quietly replaced the earlier one in the class body too.
    Route("POST", "prefix", "/api/project-pin", "_project_pin",
          ("person", "a session pins no spaces: the pins are a person's own")),
    Route("POST", "prefix", "/api/project-group", "_project_group",
          ("person", "a session has no Spaces page: the groups are a person's own"), asks=("space",)),
    Route("POST", "prefix", "/api/apps", "_apps", ("handler", "controller")),
    # A release's command before this one still asks it.
    Route("POST", "prefix", "/api/pc", "_pc", ("handler", "seen"), session=True, callers=("session",)),
    Route("POST", "prefix", "/api/project-color", "_project_color",
          ("person", "a session has no Spaces page: a space's color is a person's own"), asks=("space",)),
    Route("POST", "prefix", "/api/project-auth", "_project_auth", ("handler", "space", "git-auth")),
    Route("POST", "exact", "/api/project-ftp", "_project_ftp", ("handler", "space", "ftp")),
    Route("POST", "prefix", "/api/container", "_container", ("handler", "node:configure", "docker-write", "docker-any", "space")),
    # A GPU's .rom given on the VMs page.
    Route("POST", "exact", "/api/vms", "_vms", ("handler", "admin", "node:nodes-write", "vms-write", "space"), session=True, max_body=3 * 1024 * 1024),
    Route("POST", "prefix", "/api/dockerctl", "_docker_ctl", ("handler", "read", "docker-read", "docker-write", "node:read", "admin", "node", "space", "node:nodes-write", "node:configure", "instance:configure", "docker-any"), session=True),
    Route("POST", "prefix", "/api/rename", "_rename", ("handler", "space", "rename", "git-auth")),
    # These two before the bare prefix, or startswith swallows them.
    Route("POST", "prefix", "/api/trash-restore", "_trash_restore", ("handler", "trash", "trash-any", "space")),
    Route("POST", "prefix", "/api/trash-purge", "_trash_purge", ("handler", "trash", "trash-any")),
    Route("POST", "prefix", "/api/trash", "_trash", ("handler", "trash")),
    Route("POST", "prefix", "/api/session", "_session", ("handler", "theirs", "own")),
    Route("POST", "prefix", "/api/send", "_send", ("handler", "theirs", "own")),
    Route("POST", "prefix", "/api/say", "_say", ("handler", "space", "claude")),
    Route("POST", "prefix", "/api/chat", "_chat", ("handler", "own", "space"),
          instead="a session posts to its space's feed through its hooks, and a person's messages are theirs"),
    Route("POST", "prefix", "/api/layout", "_layout", ("handler", "own")),
    Route("POST", "exact", "/api/bell", "_bell", ("handler", "own")),
    Route("POST", "exact", "/api/notices", "_notices", ("handler", "own")),
    Route("POST", "exact", "/api/job-follow", "_job_follow", ("handler", "admin", "space", "debug")),
    Route("POST", "exact", "/api/nginx", "_nginx", ("person", "a node's proxy is a person's"), asks=("node:configure",)),
    Route("POST", "exact", "/api/scanners", "_scanners", ("person", "a node's scanners are a person's"), asks=("node:configure",)),
    Route("POST", "exact", "/api/router", "_router", ("person", "a node's router is a person's"), asks=("node:configure",)),
    Route("POST", "exact", "/api/library", "_library", ("handler", "node:configure", "admin", "work")),
    Route("POST", "exact", "/api/images", "_images", ("person", "checking for image updates is a person's"), asks=("docker-write",)),
    Route("POST", "exact", "/api/storage", "_storage", ("handler", "admin")),
    Route("POST", "exact", "/api/schedules", "_schedules", ("handler", "schedules"),
          instead="schedules are a person's: a session has no say in them"),
    Route("GET", "exact", "/api/space-schedules", "_get_space_schedules", ("handler", "space", "docker-write", "write", "unlocked")),
    Route("POST", "exact", "/api/space-schedules", "_space_schedules", ("handler", "space", "docker-write", "dial:schedules", "deploy", "unlocked"), session=True),
    Route("POST", "exact", "/api/extmounts", "_extmounts", ("admin", "the machine's other disks and shares are an administrator's")),
    Route("POST", "exact", "/api/nasapps", "_nasapps", ("handler", "docker-write", "curate")),
    Route("POST", "exact", "/api/storebackups", "_storebackups", ("admin", "the machine's backups are an administrator's")),
    Route("POST", "exact", "/api/root-hooks", "_root_hooks", ("handler", "controller")),
    Route("POST", "exact", "/api/connections", "_connections", ("handler", "admin")),
    Route("POST", "exact", "/api/clusters", "_clusters", ("handler", "instance:clusters", "node:configure")),
    Route("POST", "exact", "/api/deploy", "_deploy", ("handler", "space", "unlocked", "deploy", "write", "settings", "instance:clusters-read")),
    Route("POST", "exact", "/api/kubernetes", "_kubernetes", ("handler", "space", "unlocked", "deploy")),
    Route("POST", "exact", "/api/k8s", "_k8s", ("handler", "deploy-read", "space", "unlocked", "deploy", "dial:kube"), session=True),
    Route("POST", "prefix", "/api/pin", "_pin", ("handler", "command-pin")),
    Route("POST", "exact", "/api/reset", "_reset", ("handler", "controller")),
    Route("POST", "exact", "/api/move", "_move", ("owner", "moving the controller is its owner's")),
    Route("POST", "exact", "/api/node-files", "_node_files", ("handler", "admin")),
    Route("POST", "exact", "/api/backup", "_backup", ("owner", "a backup now is the owner's")),
    Route("POST", "prefix", "/api/create", "_create", ("handler", "create", "space", "admin", "unlocked", "node")),
    Route("POST", "prefix", "/api/profile", "_profile", ("handler", "own", "admin", "node", "space")),
    Route("POST", "prefix", "/api/git", "_git_act", ("handler", "space", "unlocked", "admin"), instead="a session uses aerie git", needs_repo=True),
    Route("POST", "exact", "/api/forge-access", "_forge_access_post",
          ("person", "an account's: a session reads it with aerie forge whoami"), needs_repo=True, asks=("space", "unlocked")),
    Route("POST", "exact", "/api/forge", "_forge", ("handler", "work", "space", "unlocked"), session=True),
    Route("POST", "prefix", "/api/project-sessions", "_project_sessions", ("handler", "settings", "space")),
    Route("POST", "prefix", "/api/unlink", "_unlink", ("handler", "git-auth")),
    Route("POST", "prefix", "/api/link", "_link", ("handler", "git-auth")),
    Route("POST", "prefix", "/api/project-job", "_project_job", ("handler", "create")),
    Route("POST", "prefix", "/api/roadmap", "_roadmap", ("handler", "space", "unlocked", "settings"),
          instead="a session reads and changes its space's roadmap with aerie roadmap", own_write=True,
          needs_repo=True),
    Route("POST", "prefix", "/api/roles", "_roles", ("handler", "admin")),
    Route("POST", "prefix", "/api/users", "_users", ("handler", "own", "admin", "space")),
    Route("POST", "prefix", "/api/toolchains", "_toolchains", ("handler", "node:toolchains-write")),
    Route("POST", "exact", "/api/agents", "_agents", ("handler", "node:toolchains-write")),
    # Which slot a session about to start takes: an account's own ask,
    # of a space it may open a terminal on.
    Route("POST", "exact", "/api/agent/slot", "_agent_slot", ("handler", "terminal")),
    # A pointer file is up to 256 kB of text, sent as a string of the body:
    # room for it with its quotes and line ends written out.
    Route("POST", "exact", "/api/toolpacks", "_toolpacks", ("handler", "toolchains-write", "curate", "admin"), session=("install",),
          instead="a session asks for a tool on its node with aerie tool install NAME, nothing else", max_body=768 * 1024),
    Route("POST", "prefix", "/api/emulator", "_emulator", ("handler", "toolchains-write", "node:toolchains-write", "admin", "space")),
    Route("POST", "prefix", "/api/logs", "_logs", ("handler", "controller")),
    Route("POST", "prefix", "/api/idle", "_idle", ("handler", "controller")),
    Route("POST", "prefix", "/api/paths", "_paths", ("person", "the controller's storage is the operator's"), asks=("controller",)),
    Route("POST", "prefix", "/api/snapshots", "_snapshots", ("person", "a space's snapshots are the operator's"),
          needs_repo=True, asks=("settings", "space")),
    Route("POST", "exact", "/api/transcripts", "_transcripts", ("handler", "own", "space"), session=("label", "note", "keep", "unkeep"),
          instead="a conversation is deleted or shared by its person, from the space's Sessions view, "
                  "not by a session"),
    Route("POST", "prefix", "/api/settings", "_settings_post", ("handler", "controller", "owner")),
    Route("POST", "exact", "/api/checks", "_checks_post", ("handler", "controller")),
    Route("POST", "exact", "/api/catalog-mirror", "_catalog_mirror_post", ("handler", "controller")),
    Route("POST", "prefix", "/api/rules", "_rules", ("handler", "space", "unlocked", "rules"),
          instead="a session cannot change the rules it is being held to: they are the operator's, written on the "
                  "space's Overview in the notebook; aerie rules reads them and keeps a session's own notes",
          own_write=True, needs_repo=True),
    Route("POST", "prefix", "/api/global-rules", "_global_rules", ("handler", "controller")),
    Route("POST", "prefix", "/api/pending", "_pending", ("handler", "space", "unlocked", "pending"),
          instead="what a session has waiting is the operator's to approve or deny, on the notebook; a session "
                  "cannot answer for itself"),
    Route("POST", "prefix", "/api/memory", "_memory", ("handler", "space", "unlocked"), session=True, own_write=True, needs_repo=True),
    # A session is told the gate's own words here, never this hint.
    Route("POST", "prefix", "/api/prefs", "_prefs_post",
          ("person", "a space's settings are the operator's: say what should change in your reply"),
          instead="a space's settings are the operator's: a session reads them with aerie settings", own_write=True,
          asks=("space", "unlocked", "node:node", "owner", "nodes-write", "docker-write", "curate", "vms-write", "deploy", "settings")),
    Route("POST", "prefix", "/api/brief", "_brief", ("handler", "space", "unlocked"), session=True, needs_repo=True),
    # The one body that is a document: a project's whole design, which its
    # own limits let run to megabytes (forty pages, sixty rules of twenty
    # thousand characters). At 64 kB a design of forty pages and thirteen
    # themes was refused as "body too large" with every part of it inside
    # its limit.
    Route("POST", "prefix", "/api/design", "_design", ("handler", "space", "unlocked"), session=True, max_body=4 * 1024 * 1024,
          own_write=True, needs_repo=True),
    Route("POST", "exact", "/api/wiki", "_wiki", ("handler", "space", "unlocked"), session=True, max_body=1024 * 1024, needs_repo=True, own_write=True),
    Route("POST", "exact", "/api/undo", "_undo", ("handler", "space", "unlocked"), session=True, own_write=True, needs_repo=True),
    Route("POST", "exact", "/api/ci-watch", "_ci_watch", ("handler", "space")),
    Route("POST", "prefix", "/api/devapp", "_devapp", ("handler", "space", "admin", "read", "docker-write", "node:configure", "docker-read", "work", "docker-any", "unlocked", "node"), session=True),
    Route("POST", "prefix", "/api/changelog", "_changelog",
          ("person", "the changelog's arrangement is the operator's: a session writes entries with `aerie "
                     "changelog add`, and corrects one with `edit`, `merge`, `split` or `rm`"), needs_repo=True, asks=("space", "unlocked")),
    Route("POST", "prefix", "/api/version", "_version", ("handler", "space", "version", "dial:release"), session=True, needs_repo=True),
    Route("POST", "prefix", "/api/tls", "_tls", ("handler", "controller")),
    Route("POST", "exact", "/api/signing", "_signing", ("handler", "dial:sign", "dial:keys", "space", "unlocked", "space-owner", "signing"),
          session=("sign", "keys", "generate", "map", "rotate", "release", "release-sign"),
          instead="a session signs with aerie sign, which never hands it the key; the keys are a person's to manage"),
    Route("POST", "exact", "/api/keys", "_keys", ("handler", "controller")),
    Route("POST", "exact", "/api/members", "_members", ("person", "who joins a space is a person's decision"), asks=("space",)),
    Route("POST", "exact", "/api/signing-backup", "_post_signing_backup", ("handler", "space", "signing")),
    Route("POST", "prefix", "/api/artifacts", "_artifacts", ("handler", "space", "unlocked"),
          instead="a session lets a capture go with aerie capture prune NAME, and a pin is a person's",
          needs_repo=True),
    Route("POST", "prefix", "/api/nodelog", "_nodelog", ("handler", "debug"), session=True),
    Route("POST", "exact", "/api/diag", "_diag", ("handler", "debug"), session=True),
    Route("POST", "exact", "/api/reports", "_reports", ("handler", "space", "controller", "controller-read", "debug"), session=True),
    Route("POST", "prefix", "/api/phone", "_phone", ("handler", "admin", "node", "space"), session=("ask", "outcome", "use"),
          instead="a session asks; a person answers", quiet=("action", ("outcome",))),
    Route("POST", "prefix", "/api/findings", "_findings_log", ("handler", "space"), needs_repo=True),
    Route("POST", "prefix", "/api/tests", "_tests", ("handler", "space", "unlocked"), session=True, needs_repo=True),
    Route("POST", "prefix", "/api/presence", "_presence", ("handler", "space"), quiet=True),
    Route("POST", "prefix", "/api/bugs", "_bugs", ("handler", "space", "unlocked"),
          instead="a session reads and files its space's bugs with aerie bug", own_write=True, needs_repo=True),
    Route("POST", "prefix", "/api/doctor", "_doctor", ("handler", "controller")),
    Route("POST", "prefix", "/api/signout", "_signout", ("handler", "node:read")),
    Route("POST", "prefix", "/api/login-code", "_login_code",
          ("person", "a session does not sign an account in or out")),
    Route("POST", "prefix", "/api/signin", "_signin", ("handler", "node:read")),
)

# The tables the dispatcher reads, each one fact of the record. The routes
# of each method, in the order they are matched: (how, path, handler).
GET_ROUTES = tuple((r.how, r.path, r.handler) for r in ROUTES if r.method == "GET" and r.how != "door")
POST_ROUTES = tuple((r.how, r.path, r.handler) for r in ROUTES if r.method == "POST" and r.how != "door")
# What each route asks of its caller, by handler. A route that names no gate
# has no line here, and route_gate refuses it.
ROUTE_GATES = {r.handler: r.gate for r in ROUTES if r.gate is not None}
# What a session's token reaches, by handler; the actions where only some
# are a session's, with what the refusal of any other says; and what a
# session does instead of a route that is not its own.
SESSION_ROUTES = frozenset(r.handler for r in ROUTES if r.how != "door" and r.session)
SESSION_ACTIONS = {r.handler: (r.session, r.instead) for r in ROUTES if isinstance(r.session, tuple)}
SESSION_INSTEAD = {r.handler: r.instead for r in ROUTES if r.instead and not r.session}
SESSION_REFUSED = ("a session's token does not reach this: it opens what a session's own verbs use, "
                   "and the rest of the controller is a person's")
# What an editor's own sign-in reaches (a device token of the kind editor,
# traded for the person's password once, with their second factor): a
# space's files, the status its Open Session reads, and an agent's session
# in a terminal (_termws). The person's rights decide each, as they do in a
# browser; the rest of the dashboard is not an editor's.
SESSION_NOT_THE_PAGE = ("the dashboard is a person's: a session's token opens none of its page, its terminals or its screens. "
                        "A session reads and changes its space through aerie")
# The POSTs whose bodies are streamed, each with a door of its own ahead of
# the matched routes.
STREAMED_DOORS = {r.path: r.handler for r in ROUTES if r.how == "door"}
# The routes' own body caps, beside the agent's.
MAX_BODY_FOR.update({r.path: r.max_body for r in ROUTES if r.max_body is not None})
# The paths whose writes the sessions are told of.
OWN_WRITE_ROUTES = tuple(r.path for r in ROUTES if r.own_write)
# The paths a project with no repository is refused.
WORK_REFUSED = {r.path for r in ROUTES if r.needs_repo}
# The POSTs the audit leaves out, by path: None for every one, or the field
# of the request the handler reads its word from and the words left out.
QUIET_POSTS = {r.path: None if r.quiet is True else (r.quiet[0], frozenset(r.quiet[1])) for r in ROUTES if r.quiet}


# The API a session's command speaks: the `aerie` a session runs is the
# bundle its node holds, which may be an older build's than this controller
# (a terminal keeps the one it began with), so the command says which API it
# speaks in X-Session-Api (lib/bbapi.py CLI_API; none said is 1, the commands
# from before it said one) and one older than SESSION_API_MIN is refused in
# a sentence that says what brings it up to date, where it used to meet
# whatever an answer it no longer understood did to it. SESSION_API moves
# with a change an older command would misread; SESSION_API_MIN with the
# removal of what it superseded, never before the release after the command
# changed. Between the two, a route a session's command calls only ever
# gains fields.
# 2: `aerie rules --json` is the rules' document, as --json is on every verb;
#    a command that says 1 asked it for the plain list and is answered that.
SESSION_API = 2
SESSION_API_MIN = 1


def session_api_refused(said):
    """Why a session's command speaking API `said` is refused, or ""."""
    try:
        n = int(said or 1)
    except (TypeError, ValueError):
        n = 0
    if n >= SESSION_API_MIN:
        return ""
    return (f"this aerie command speaks the session API {n} and the controller needs {SESSION_API_MIN} or newer: "
            "it is the copy this node holds, which the controller brings up to date by itself, so open the session's terminal again in a minute")


def route_gate(name, me, action=None):
    """Why this caller may not reach the handler `name`, or "" (ROUTE_GATES,
    and for a session SESSION_ROUTES before anything else, then the route's
    actions where SESSION_ACTIONS names them: `action` is the request's, for
    a POST)."""
    g = ROUTE_GATES.get(name)
    if g is None:
        return "this route names no permission (ROUTE_GATES), so it is not served"
    me = me or {}
    if me.get("session") and name not in SESSION_ROUTES:
        instead = g[1] if g[0] != "handler" else SESSION_INSTEAD.get(name, "")
        return SESSION_REFUSED + (". " + instead[0].upper() + instead[1:] if instead else "")
    if me.get("session") and action is not None and name in SESSION_ACTIONS and action not in SESSION_ACTIONS[name][0]:
        return SESSION_ACTIONS[name][1]
    if g[0] == "handler":
        return ""
    kind, words = g
    if me.get("session"):
        return words
    if kind == "owner" and not users.is_owner(me):
        return words
    if kind == "admin" and not users.is_admin(me):
        return words
    return ""


# The mark a Finish of the setup leaves under the state, never taken off: a
# move lands only on a controller never finished (Handler._move_land), and
# the setup_done setting alone could be turned back.
# The first account is made by whoever reaches the setup page first,
# so the page takes one only for a while after a start: the person who just
# started AerieOS is there, and somebody on the network who finds it later
# is not let in first (Portainer's way: no code to type).
SETUP_WINDOW_S = 15 * 60
SETUP_SHUT_SAID = ("Setting up is open for 15 minutes after AerieOS starts, so nobody else on the network can claim "
                   "it first. Restart AerieOS (its container, or its machine) to open it again.")
ACCOUNTS_UNREADABLE = "The accounts file in /config (users.json) is there and cannot be read, so nobody can sign in and no first account is offered over it. Put back a copy from /config/backups, or mend the file, then restart."
FACTORS_UNREADABLE = ("The second factors' file in /config (two-factor.json) is there and cannot be read, so nobody is signed in on a password alone. "
                      "Put back a copy from /config/backups, or mend the file.")
SETUP_FINISHED = ".setup-finished"


def setup_finished():
    return (Path(STATE) / SETUP_FINISHED).is_file()


# One landing at a time, held from its upload through the restart it ends in
# (Handler._receive_move).
_landing_lock = threading.Lock()


# How long a press of Check now waits for a look at the same space's CI that
# is already going.
CI_WATCH_WAIT_S = 60


# The answers that say a post was refused, which the audit keeps no row of:
# not signed in, not allowed, and no such space, which is what an account
# that does not see a space is told of it.
AUDIT_REFUSALS = (401, 403, 404)


# How long a connection waits for a request's first byte, a kept one's next
# among them.
KEEP_IDLE_S = 30
# ...and how long the request's line and headers may take from that byte
# on, the TLS handshake in front of them included.
HEAD_S = 30
# ...and a body a handler reads whole: this long, and a second more for every
# BODY_RATE bytes it says it carries.
BODY_S = 30
BODY_RATE = 8192


class HeadReader:
    """A request's line and headers read under one deadline: the stream a
    handler reads them from, each line taken a read of the socket at a
    time, the socket's timeout what is left of the deadline at each.
    A timeout on the socket alone is per read, which a client that sends a
    byte now and then never meets. The deadline is `idle` until the first
    byte comes and `head` from then on."""

    def __init__(self, conn, rfile, idle, head):
        self.conn, self.rfile, self.head = conn, rfile, head
        self.end, self.begun = time.monotonic() + idle, False

    def readline(self, limit=-1):
        out = bytearray()
        while limit < 0 or len(out) < limit:
            left = self.end - time.monotonic()
            if left <= 0:
                raise TimeoutError("the request did not arrive in time")
            self.conn.settimeout(left)
            seen = self.rfile.peek(1)
            if not seen:
                break
            if not self.begun:
                self.begun, self.end = True, time.monotonic() + self.head
            cut = seen.find(b"\n") + 1 or len(seen)
            out += self.rfile.read(cut if limit < 0 else min(cut, limit - len(out)))
            if out.endswith(b"\n"):
                break
        return bytes(out)


# Where a sign-in goes on to: a path on this dashboard and nothing else. A
# backslash reads as a slash to a browser (/\\evil.example is //evil.example),
# and a control character in a Location header is a header of its own, so
# only a plain local path is taken (the review of 26 Nov).
_NEXT = re.compile(r"/(?![/\\])[^\x00-\x1f\x7f\\]*")


def _local_next(nxt):
    nxt = str(nxt or "/")
    return nxt if _NEXT.fullmatch(nxt) else "/"


def session_nodes(me):
    """The node ids a session's token may look at: where its own space
    runs and hosts, and where the spaces it reads do. A session once read
    every node's whole record (other accounts' session names, working
    folders and pane titles among it), where its own person saw only their
    spaces' nodes."""
    want = set()
    for name in project_names(me):
        pr = prefs.get(name)
        want.update([pr.get("node") or "", *(pr.get("nodes") or [])])
    want.discard("")
    return want


class Handler(BaseHTTPRequestHandler):
    server_version = f"{product.SLUG}-dashboard"
    # Kept connections: every poll and every file was a new
    # connection and a thread, and over TLS a handshake. A reply whose end
    # the client cannot know (no Content-Length: a stream, a websocket, a
    # reply written by hand or none at all) ends its connection, and so does
    # a request that carried a body, which a handler may not have read whole.
    protocol_version = "HTTP/1.1"
    # ...with Nagle's algorithm off: a reply goes as headers, then a body, and
    # on a kept connection the body waited for the client's delayed ack, 40
    # ms a reply where a connection of its own took 3.
    disable_nagle_algorithm = True

    def log_message(self, fmt, *args):      # quieter than the default
        pass

    def handle_one_request(self):
        # A request's first byte is waited for KEEP_IDLE_S at most, a first
        # request's as a kept connection's next, and its line and headers
        # HEAD_S from there (HeadReader): a connection that sends nothing, or
        # a header it never finishes, gives its thread back. parse_request
        # takes the limit off once the headers have come.
        whole = self.rfile
        self.rfile = HeadReader(self.connection, whole, KEEP_IDLE_S, HEAD_S)
        try:
            super().handle_one_request()
        finally:
            self.rfile = whole

    def parse_request(self):
        # ...and the last reply's headers are forgotten before this request's
        # first: an Expect: 100-continue (curl's, for a larger body) is
        # answered in here with headers of its own.
        self._sent = None
        try:
            return super().parse_request()
        finally:
            # The handler reads the body from the stream itself, and waits as
            # long as its work takes: a long poll, a stream, a socket.
            if isinstance(self.rfile, HeadReader):
                self.rfile = self.rfile.rfile
            self.connection.settimeout(None)

    def _read_body(self, n):
        """The n bytes of the request's body, fewer where the client ended
        it short, or None with a 408 written and the connection ended when
        they did not come within the deadline (BODY_S, BODY_RATE): a client
        that says a length and sends nothing, or a byte now and then, does
        not hold the thread."""
        end = time.monotonic() + BODY_S + n / BODY_RATE
        out = bytearray()
        try:
            while len(out) < n:
                left = end - time.monotonic()
                if left <= 0:
                    raise TimeoutError
                self.connection.settimeout(left)
                chunk = self.rfile.read1(min(65536, n - len(out)))
                if not chunk:
                    break
                out += chunk
        except TimeoutError:
            # The refusal itself waits no longer than the headers did.
            self.connection.settimeout(HEAD_S)
            self.close_connection = True
            with contextlib.suppress(OSError):
                self._json({"error": "the request's body did not arrive in time"}, 408)
            return None
        self.connection.settimeout(None)
        return bytes(out)

    def send_response(self, code, message=None):
        self._sent = {"code": code, "length": False, "connection": False}
        super().send_response(code, message)

    def send_header(self, keyword, value):
        # A line break in a header is a header of the caller's making: none
        # is ever meant, so none is sent.
        if any(c in str(value) for c in "\r\n") or any(c in str(keyword) for c in "\r\n:"):
            raise ValueError(f"a header with a line break: {keyword}")
        sent = getattr(self, "_sent", None)
        if sent is not None:
            k = keyword.lower()
            sent["length"] = sent["length"] or k == "content-length"
            sent["connection"] = sent["connection"] or k == "connection"
        super().send_header(keyword, value)

    def end_headers(self):
        sent = getattr(self, "_sent", None)
        if sent is not None and sent["code"] == 101:
            self.close_connection = True
        elif sent is not None and not sent["connection"] and (
                (not sent["length"] and sent["code"] not in (204, 304)) or self._had_body()):
            self.send_header("Connection", "close")
        # HSTS to the Let's Encrypt name alone, over TLS.
        if sent is not None and tls.over_tls(self.connection) and \
                (v := tls.hsts(settings.get, self.headers.get("Host", "") if self.headers else "")):
            self.send_header("Strict-Transport-Security", v)
        super().end_headers()

    def _had_body(self):
        h = self.headers
        return bool(h is not None and (h.get("Transfer-Encoding")
                                       or (h.get("Content-Length") or "0").strip() not in ("", "0")))

    def _who(self):
        """The account making this request, or None, proved once a request:
        the gates and the handler each asked, four to six
        times a request, and each proof read the accounts, the sign-ins and
        the second factors again. Kept on the handler for this request only
        (_begin forgets it, the instance outliving a request on a kept
        connection), and proved again once the request writes a state file
        (an account renamed, a password or a second factor changed) or holds
        longer than a request's moment (a terminal's socket)."""
        memo = getattr(self, "_who_memo", None)
        if memo is not None and memo[0] == statefile.writes_here() \
                and time.monotonic() - memo[1] < statefile.REQUEST_HOLD_S:
            return memo[2]
        u = self._who_proved()
        self._who_memo = (statefile.writes_here(), time.monotonic(), u)
        return u

    def _who_proved(self):
        """The account making this request, or None. Kept for the notebook's
        logs on the way past (writer_name), so an entry can say WHICH person
        wrote it. See _who_raw for how the principal itself is proved."""
        u = self._who_raw()
        # Maintenance mode (kept_out): anybody but the owner is not signed in
        # for now, and _deny says why. Reset per request, as _renewed is.
        self._maint = kept_out(u)
        if self._maint:
            u = None
        _writing.who = u
        # Whose work this request's git is: the person, or the person
        # a session was started for; and their sign-in, seen.
        gitcreds.ACTING.set(users.whose(u) if u else "")
        if u and u.get("lid"):
            # Bound to the browser it was made in: from
            # another, or once ended from Profile, the cookie is nobody's.
            if not logins.seen(users.uid_of(u), u["lid"], self.headers.get("User-Agent", ""), self._client_ip()):
                db.audit(f"user:{u.get('name')}", "sign-in refused", "another browser, or a sign-in ended",
                         {"agent": logins.browser_words(self.headers.get("User-Agent", ""))})
                _writing.who = None
                gitcreds.ACTING.set("")
                return None
        elif u and not u.get("session") and self.headers.get("Authorization", "").startswith("Basic "):
            # The password proved on this request is a sign-in for a while.
            logins.basic(users.uid_of(u))
        return u

    def _client_ip(self):
        """The address this request came from, as a sign-in's row keeps it:
        the socket's, or what a proxy this install trusts passes on (_peer).
        A header anybody can send is not where they are."""
        return self._peer()

    def _peer(self):
        """What wrong passwords are counted against (users.authenticate):
        the socket's own address, which a client cannot write, or, where
        the socket is a proxy this install trusts, the address it passes on
        (users.counted_address): the install's own tunnel, which dials in
        from this machine while it runs, and any proxy named in Settings."""
        try:
            sock = str(self.client_address[0])[:45]
        except (AttributeError, IndexError, TypeError):
            return ""
        trusted = str(settings.get("trusted_proxies") or "").replace(",", " ").split()
        with contextlib.suppress(Exception):                # noqa: BLE001 (the tunnel's state never fails a sign-in)
            if tunnel.running():
                trusted += ["127.0.0.0/8", "::1"]
        return users.counted_address(sock, self.headers.get("X-Forwarded-For", ""), trusted)

    def _mint_lid(self, u):
        """A sign-in row for this browser (logins.mint): what the cookie
        names, bound to the browser's User-Agent."""
        return logins.mint(u.get("uid") or "", "", self.headers.get("User-Agent", ""), self._client_ip())

    def _who_raw(self):
        """_who_raw_proved, once a request as _who is: the
        gates ask it beside _who. The flags it sets (_basic_2fa, _renewed)
        stay as the first proof left them."""
        memo = getattr(self, "_who_raw_memo", None)
        if memo is not None and memo[0] == statefile.writes_here() \
                and time.monotonic() - memo[1] < statefile.REQUEST_HOLD_S:
            return memo[2]
        u = self._who_raw_proved()
        self._who_raw_memo = (statefile.writes_here(), time.monotonic(), u)
        return u

    def _who_raw_proved(self):
        """The account making this request, or None.

        Kept for this request only (_who_raw), and forgotten by _begin as the
        next one starts: BaseHTTPRequestHandler reuses one instance for the
        life of a connection, so a principal left on `self` would outlive the
        request that proved it, a cross-request credential leak once a
        connection carries more than one. users.authenticate_pair remembers
        a verified password for a minute besides, so a proof is a digest and a
        dict lookup rather than a pbkdf2.

        Basic and the cookie both land here. Basic is what `aerie` and the test
        suite send; the cookie is what a browser gets from the login page.
        """
        self._basic_2fa = False
        hdr = self.headers.get("Authorization", "")
        if hdr.startswith("Bearer ") and hdr[7:].strip().startswith(devices.PREFIX):
            # The phone app's device token: what it traded the
            # password for once, at sign-in, its second factor with it. It
            # is that person, as the password was, and Profile's Disconnect
            # ends it. A PC's speaks only to its own door.
            d = devices.authenticate(hdr[7:].strip())
            if d.get("error") or d.get("kind") != "phone":
                return None
            u = users.get((d.get("account") or {}).get("name") or "")
            return dict(u, device=d["device"]) if u else None
        if hdr.startswith("Bearer "):
            # A session's scoped token: one project, user rights, an expiry.
            # Never a person, so it can do what a user can do on that project
            # and nothing else (bug #16).
            tok = hdr[7:].strip()
            who = users.session_principal(tok)
            # ...widened to the projects its own reads (prefs.reads), read
            # from the settings on every request rather than baked into the
            # token, so a change in the dialog reaches a running session.
            if who:
                who = users.with_reads(who, prefs.reads_trees(who["session"]))
            # Past half its life, the answer to this request carries a fresh
            # one (users.renewal): set here, sent by _json, so a session in
            # use never runs out. Reset per request, because the handler instance
            # outlives one.
            self._renewed = users.renewal(tok) if who else ""
            return who
        if hdr.startswith("Basic "):
            try:
                given = base64.b64decode(hdr[6:]).decode("utf-8", "replace")
            except (ValueError, UnicodeDecodeError):
                return None
            # The whole "user:password" is checked at once, so a correct name
            # with a wrong password is indistinguishable from both being wrong.
            u = users.authenticate_pair(given, where=self._peer())
            # A password alone does not open an account with a second factor:
            # bb from a dashboard terminal carries its token instead.
            if u and mfa.enabled(u.get("uid", "")):
                self._basic_2fa = True
                return None
            return u
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "bb_session":
                u = token_user(v.strip())
                if u:
                    return u
        return None

    def _authed(self):
        return self._who() is not None

    def _principal(self):
        """What the audit rows should say this was: the account's name, so a
        log of several people's changes says whose each was."""
        u = self._who()
        return f"user:{u['name']}" if u else "anonymous"

    def _space_write(self, area, req):
        """The space a write names, once this account may act in `area` on it
        and has taken it on, or "" with the refusal already written: the
        three questions a space's own write asks, asked once."""
        name = self._project_asked(req)
        if not name or self._refused(area, name) or self._readonly(name):
            return ""
        return name

    def _notebook_write(self, req, reads=()):
        """The space a notebook route's call names, once this account may
        make it, or "" with the refusal written: any account that sees the
        space for the actions named in `reads`, and for every other action
        one that has taken it on and is not locked out of it (_readonly,
        403). One door for the notebook's routes, where each hand-rolled its
        own and a locked space answered 409 on some and 403 on others."""
        name = self._project_asked(req)
        if not name:
            return ""
        if field(req, "action") in reads:
            return name
        return "" if self._readonly(name) else name

    def _readonly(self, name):
        """True, with the 403 already written, when this account may see the
        project but has not taken it on.

        The counterpart to _refused for the handlers whose other check is "is
        this a project you can see". Seeing and working are separate
        questions, so every write that names a project asks this too.
        """
        why = users.may(self._who(), "write", name)
        # ...and a project its owner has locked is nobody else's to change,
        # whoever they are.
        if not why and (bad := projects.locked_out(name, users.whose(self._who()))):
            why = bad["error"]
        if not why:
            return False
        self._json({"error": why}, 403)
        return True

    def _not_project(self, name):
        """True, with the 400 already written, when `name` is not a project
        this account sees. The same shape as _refused: a guard that returns
        a bool. Twenty-nine handlers each rebuilt the visible set and wrote
        the same reply before this existed."""
        if name and name in set(project_names(self._who())):
            return False
        self._json({"error": refusals.no_space(name)}, 400)
        return True

    def _project_asked(self, req=None, *, query=None, write=False, files=False):
        """The project a request names, or None with the refusal already
        written: the opening of every handler that works on one project.
        The name is the body's `project` field when a body is given, the
        query's otherwise (`query` when the handler has parsed it already).
        It is refused by _not_project when it is not a project this account
        sees, for a read by Spaces Read on it (its notebook and code, as the
        area says: being on the space's list
        through any role is not enough) and for a `write` by _readonly, in that
        order, which is the order a person hears them in. The files (the
        File access area's own gate) pass `files` and ask their own."""
        if req is not None:
            name = field(req, "project")
        else:
            name = (self._q() if query is None else query).get("project", [""])[0]
        if self._not_project(name) or (write and self._readonly(name)) \
                or (not write and not files and self._refused("read", name)):
            return None
        return name

    def _not_space(self, key):
        """True, with the 400 written, when `key` is not a space's key this
        account sees: what a whole space's verbs (rename, delete, a repository
        put into it) ask of the key they name. _not_card's question without
        its fall back to a repository's name; five handlers wrote it out.
        """
        if key and registry.is_repos(key) and users.may_see(self._who(), key):
            return False
        self._json({"error": refusals.no_space(key)}, 400)
        return True

    def _not_card(self, name):
        """_not_project, for what is a whole project's (its pin,
        group, color, lock, archive, name and its deletion): a project's key
        this account sees passes too, one with no repository in it as much
        as any."""
        if name and registry.is_repos(name) and users.may_see(self._who(), name):
            return False
        return self._not_project(name)

    def _q(self):
        """The request's query string, parsed: {name: [values]}, a name
        with an empty value left out, as parse_qs has it. One way to read
        it, where sixty-five handlers spelled the parse three ways."""
        return urllib.parse.parse_qs(self.path.partition("?")[2])

    def _nodes_down(self):
        """The reply of every route that needs the node store when it did
        not open: one sentence with the reason, and 500. Twelve handlers
        each worded it, one of them with a 200."""
        return self._json({"error": "the node store did not open: " + NODES_DOWN}, 500)

    def _result(self, r, bad=400):
        """A module's {ok} or {error} answer as the reply: `bad` when it
        carries an error, 200 otherwise."""
        return self._json(r, bad if r.get("error") else 200)

    def _service_may(self, me, nid):
        """What this account may do with a node's services (nginx, the
        scanners, the model router) on `nid`: "write" with Configure Write on
        it, "read" with Configure Read or Nodes Read on it, "" with neither
        (the pages were drawn whole on Nodes Read, every control live,
        and refused on the press)."""
        if not users.may_node(me, "configure", nid):
            return "write"
        if not users.may_node(me, "configure-read", nid) or not users.may_node(me, "nodes-read", nid):
            return "read"
        return ""

    def _services_read_why(self, me):
        """Why this account reads no node's services page at all, "" when it
        reads one: an administrator, or Nodes or Configure held anywhere."""
        if users.is_admin(me or {}) or roles.level_of(me or {}, "nodes") or roles.level_of(me or {}, "configure"):
            return ""
        return "a node's services are read with Configure or Nodes Read on it: an administrator gives one on the Users page"

    def _refused_nodes(self, ids):
        """True, with the 403 written, unless this account may choose each of
        the nodes `ids` names for a space (Nodes Write on it; none named
        reaches no node and asks nothing): asked of the space instead of a
        node, a role on one node
        set any."""
        ids = [str(n).strip() for n in ids or [] if str(n or "").strip()]
        for nid in ids:
            if self._refused_on_node("node", nid):
                return True
        return False

    def _ws_refused(self):
        """True, with the 403 written, when a websocket is asked from another
        site (_ws_cross_origin's reason): three sockets wrote it out."""
        cross = self._ws_cross_origin()
        if not cross:
            return False
        self._json({"error": cross}, 403)
        return True

    def _feature_off(self, method, path, req=None):
        """True, with the 403 written, when what `method path` reaches is a
        feature this install switched off (FEATURES_OFF): the reason and
        off, which the page draws as a dead control with its reason. Four
        doors wrote it out."""
        why = featuresoff.refused(method, path, req) if req is not None else featuresoff.refused(method, path)
        if not why:
            return False
        self._json({"error": why, "off": True}, 403)
        return True

    def _account(self, behind=False):
        """(the caller, its account's uid), or (None, "") with the 403 written
        when it is no account. `behind` reads the account a session's token
        stands for (users.whose), else the caller's own (users.uid_of). Six
        handlers each wrote this out."""
        me = self._who()
        uid = (users.whose(me) if behind else users.uid_of(me)) if me else ""
        if not me or not uid:
            self._json({"error": refusals.NO_ACCOUNT}, 403)
            return None, ""
        return me, uid

    def _session_elsewhere(self, name, words):
        """True, with the 403 written, when a session asks about a space other
        than its own; `words` says what a session does here instead. Its own
        is any repository of its space, as users.may_work holds it: eight
        handlers each compared the raw name, so a session was refused on its
        own space's second repository."""
        sess = (self._who() or {}).get("session")
        if not sess or name == sess or users.key_of(name or "") == users.key_of(sess):
            return False
        self._json({"error": words}, 403)
        return True

    def _refused_on_node(self, action, nid):
        """True, with the 403 written, when this account may not do `action`
        (an area of a node's: Configure, Install, Nodes) on the node `nid`,
        or, with no node, on every node: an action across all of them asks
        for a role holding the area on every one
        (a node's services were gated by Containers Write held on any space)."""
        who = self._who()
        why = users.may_node(who, action, nid) if nid else users.may_instance(who, action, "")
        if not why:
            return False
        self._json({"error": why}, 403)
        return True

    def _refused_instance(self, action, inst, name=""):
        """True, with the 403 written, when this account may not do `action`
        on one instance of its area held instance by instance (a cluster:
        roles.INSTANCE_AREAS), or, with `inst` "", on a new one, which a role
        holding the area on some alone does not reach. `name` is how
        the refusal names it."""
        why = users.may_instance(self._who(), action, inst, name)
        if not why:
            return False
        self._json({"error": why}, 403)
        return True

    def _refused(self, action, project=None):
        """True, with the 403 already written, when this account may not.

            if self._refused("rename", name):
                return

        Returns a BOOLEAN, and the name says so. The first version returned
        "the response" and read as `if (no := self._may(...)): return no`,
        which looks exactly like a guard and is not one: _json writes the
        reply and returns None, so the caller got its 403 while the handler
        carried on and did the thing anyway. The NODES suite caught it (a
        refused enrollment that left a node behind) because the assertion on
        the refusal itself passed perfectly. A guard that returns the thing it
        wrote is a guard that can be used wrongly, so it returns a bool.

        The project filter in project_list() does most of the authorizing;
        this is the rest: the verbs a `user` may not use on a project they DO
        have, and the surfaces that are not projects at all. Named actions
        rather than anything derived from the URL, so restricting a verb is a
        decision somebody makes rather than a default they inherit.
        """
        why = users.may(self._who(), action, project)
        if not why:
            return False
        self._json({"error": why}, 403)
        return True

    def _session_held(self, action, project):
        """True, with the 403 written, when the account a session works for
        may not do `action` on `project` itself
        (a session's own routes followed its space's dial and never asked its
        account, so a session did what its person could not). A session no
        account was minted for (the controller's own) answers to the dials
        alone, as everywhere."""
        if (why := users._session_account_why(self._who() or {}, action, project)):
            self._json({"error": why}, 403)
            return True
        return False

    def _dialed(self, project, dial, instead="", person=False):
        """What a space's Agents-may dial says of a session's ask: "auto",
        where it is done now, or "ask", where it waits for the owner on the
        bell; None, with the 403 already written, where the dial says deny,
        in the dial's own sentence (DIALS) and `instead`, what a person does
        in its place. A `person` at the page is under no dial: "auto", and
        the settings are not read."""
        if person:
            return "auto"
        mode = (prefs.get(project) or {}).get(dial) or "ask"
        if mode == "deny":
            does, named = DIALS[dial]
            self._json({"error": f"{project}'s settings say a coding agent does not {does} (Agents may: {named}){instead}"}, 403)
            return None
        # ...and never past what the session's account may do (DIAL_ACTION).
        if (action := DIAL_ACTION.get(dial)) and (why := users._session_account_why(self._who() or {}, action, project)):
            self._json({"error": why}, 403)
            return None
        return mode

    def _deny(self):
        """Not signed in. A person gets the login page, code gets a plain
        401, never a WWW-Authenticate challenge, which is what summons the
        browser's own dialog. Anything fetching /api/ is the page's JS (or
        curl), and both handle a 401 better than a redirect-to-HTML."""
        # /metrics too: a scraper following a redirect to the login page
        # would parse HTML as an exposition and report the target down.
        api = self.path.split("?")[0].startswith("/api/") or self.path == "/metrics"
        if getattr(self, "_maint", False):
            # Signed in, and kept out while the owner works: told so, and the
            # cookie kept, so the page is back the moment it ends.
            if api:
                return self._json({"error": MAINTENANCE_SAID, "maintenance": True}, 503)
            return self._login_page(MAINTENANCE_SAID, nxt=self.path)
        if api:
            if getattr(self, "_basic_2fa", False):
                self._basic_2fa = False
                return self._json({"error": "this account has two-factor sign-in, so its password alone opens "
                                            "nothing: use aerie from a dashboard terminal, which carries its own token"}, 401)
            return self._json({"error": "not signed in"}, 401)
        nxt = urllib.parse.quote(self.path, safe="/?=&")
        self.send_response(302)
        self.send_header("Location", f"/login?next={nxt}")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _login_page(self, error="", setup=False, name="", nxt="/", walk=""):
        """The sign-in card, or the first-run card when nobody owns this box.

        One template: the difference between them is three fields and the
        copy, and two pages would have drifted apart the first time either was
        touched.
        """
        if not error and not setup and settings.get("maintenance_mode"):
            error = MAINTENANCE_SAID
        shut = setup and time.time() - STARTED > SETUP_WINDOW_S
        if shut:
            error = SETUP_SHUT_SAID
        err = f'<p class="err">{error}</p>' if error else ""
        # A browser that lost its way back in while a move is being set up:
        # the account has no password anybody chose (_setup_post).
        if not setup and users.owner_name() == move.SETUP_ACCOUNT and not settings.get("setup_done"):
            err += f'<p class="note">Setting up a move here? Sign in as <b>{move.SETUP_ACCOUNT}</b> with the move token.</p>'
        # The first page asks: moving here, or a new
        # start. A stick's plan that names disks has answered it already, and
        # an install that takes a move with no account says that it can.
        moving = bool(setup and (walk == "move" or (firstboot.view() or {}).get("adopt")))
        move_now = "" if nodes.on_stick() else ('<p class="note"><a href="/login/move">Already have the token and the bundle?'
                                                 ' Land it now, with no account</a>.</p>')
        body = (LOGIN_HTML
                .replace("<!--TITLE-->", "set up" if setup else "sign in")
                .replace("<!--SAID-->", "Make the first account" if setup else "Sign in to continue")
                .replace("<!--ACTION-->", "/setup" if setup else "/login")
                .replace("<!--FIELDS-->", "" if shut else SETUP_FIELDS if setup else LOGIN_FIELDS)
                .replace("<!--WALKNEW-->", "" if moving else " checked")
                .replace("<!--WALKMOVE-->", " checked" if moving else "")
                .replace("<!--MOVENOW-->", move_now)
                .replace("<!--ERR-->", err)
                # What was typed comes back with a refusal: a wrong password
                # keeps the username and where it was going.
                .replace("<!--NAME-->", html_escape(name, quote=True))
                .replace("<!--NEXT-->", html_escape(nxt or "/", quote=True))
                .replace("<!--BANNER-->", featuresoff.banner_html())).encode()
        self._card_page(body)

    def _card_page(self, body):
        """A page made from LOGIN_HTML, sent with the headers each of them has."""
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Security-Policy", csp.header(body))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _install_page(self, error=""):
        """The installer's card, where this start is the medium's Install
        entry (osinstall): the disk AerieOS goes on for the machine's own
        screen, and for any other browser where the install is happening."""
        v = osinstall.view()
        here = osinstall.at_screen(self.client_address[0] if self.client_address else "", self.headers)
        title, said, fields, again = osinstall.fields(v, error) if here else osinstall.away_fields(v)
        body = (LOGIN_HTML
                .replace("<!--TITLE-->", title)
                .replace("<!--SAID-->", html_escape(said))
                .replace("<!--ACTION-->", "/install")
                .replace("<!--FIELDS-->", fields)
                .replace("<!--BANNER-->", "")).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Security-Policy", csp.header(body))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        # A page that waits (the machine still starting, a disk being laid
        # out) asks again by itself, with no script.
        if again and not error:
            self.send_header("Refresh", f"{again}; url=/")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _install_post(self):
        """POST /install and /install/restart: the disk picked on the
        machine's own screen laid out, and the restart after it. Taken from
        that screen alone, and never from another site's page; every other
        door of a first run answers with the card while the installer was
        asked for."""
        path = self.path.split("?")[0]
        form = self._read_form()
        if form is None:
            return None
        if path not in ("/install", "/install/restart") or self._post_cross_site() \
                or not osinstall.at_screen(self.client_address[0] if self.client_address else "", self.headers):
            return self._install_page()
        if path == "/install/restart":
            return self._install_page(osinstall.restart())
        return self._install_page(osinstall.start(form.get("disk", [""])[0], form.get("sure", [""])[0] == "1",
                                                  form.get("feature", [])))

    def _content_length(self, bad=-1, missing=0):
        """How long the request says its body is: `missing` where it says
        nothing, `bad` where what it says is no number. The limits, and
        whether a body of nothing is one, are each caller's own."""
        try:
            return int(self.headers.get("Content-Length", missing))
        except ValueError:
            return bad

    def _read_form(self):
        """The fields of a form a page of the sign-in posts, as parse_qs
        gives them, each a list. None means an answer was already sent."""
        n = self._content_length(bad=None)
        if n is None:
            self._json({"error": "bad request"}, 400)
            return None
        try:
            if not 0 <= n <= MAX_BODY:
                self._json({"error": "body too large"}, 413)
                return None
            body = self._read_body(n)
            return None if body is None else urllib.parse.parse_qs(body.decode("utf-8", "replace"))
        except (ValueError, TypeError):
            self._json({"error": "bad request"}, 400)
            return None

    def _setup_shut(self):
        """Why a first-run door takes nothing now, or "": asked from
        another site's page, which could have made the owner for whoever
        built it, or past SETUP_WINDOW_S after this start."""
        if self._post_cross_site():
            return "The first account is made from this page, not from another site's."
        if time.time() - STARTED > SETUP_WINDOW_S:
            return SETUP_SHUT_SAID
        return ""

    def _setup_post(self):
        """Make the owner, once. Refused the moment there is one.

        Checked against the store rather than a flag: "has anybody claimed
        this box" is a question with an answer already, and a second copy of
        it is one more thing that can disagree.
        """
        if users.unreadable():
            return self._login_page(ACCOUNTS_UNREADABLE)
        if users.all_users():
            return self._login_page("This container already has an account.")
        if (why := self._setup_shut()):
            return self._login_page(why, setup=True)
        form = self._read_form()
        if form is None:
            return None
        name = form.get("username", [""])[0]
        pw, pw2 = form.get("password", [""])[0], form.get("password2", [""])[0]
        # Moving here: the accounts arrive with the
        # move, so nobody invents one to set the disks up with. The walk's
        # steps still need somebody signed in, so the token the person has
        # with them anyway is that account's password, and the way back in
        # from another browser; it goes when the move lands.
        if form.get("walk", [""])[0] == "move":
            token = form.get("move_token", [""])[0].strip()
            if not move.token_shaped(token):
                return self._login_page("That is not a move token. It is shown once, when the old controller prepares the move.", setup=True, walk="move")
            name, pw, pw2 = move.SETUP_ACCOUNT, token, token
            move.keep_setup_token(token)
        if pw != pw2:
            return self._login_page("Those two passwords are not the same.",
                                    setup=True)
        # A /config the account cannot write is said on the page with what to
        # do, not answered as a raw error the browser shows as text.
        try:
            r = users.claim(name, pw)
        except OSError as e:
            return self._login_page(
                f"The account could not be saved: {STATE} is not writable here ({e.strerror}). "
                f"On the host, chown the folder mounted at {STATE} to the PUID and PGID the "
                "container runs as, and restart it.", setup=True)
        if r.get("error"):
            return self._login_page(r["error"], setup=True)
        print(f"dashboard: {name} claimed this container as the owner",
              flush=True)
        # ...and the people a stick's plan named, where it came with no
        # owner's password.
        firstboot.people_after_claim()
        # Then the rest of the setup page, which ends with a node.
        settings.set_many({"setup_done": False})
        # Straight in, rather than back to a sign-in they just proved: they
        # typed the password twice thirty seconds ago. What they answered goes
        # with them, for the setup page's walk.
        walk = form.get("walk", [""])[0]
        self.send_response(303)
        self.send_header("Location", f"/?walk={walk}" if walk in ("move", "fresh") else "/")
        self.send_header("Set-Cookie",
                         f"bb_session={make_token(users.get(name), self._mint_lid(users.get(name)))}; Path=/; "
                         f"Max-Age={SESSION_DAYS * 86400}; HttpOnly; SameSite=Strict"
                         + ("; Secure" if self._over_tls() else ""))
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _login_post(self):
        form = self._read_form()
        if form is None:
            return None
        u = users.authenticate(form.get("username", [""])[0],
                               form.get("password", [""])[0], where=self._peer())
        if u:
            users.smb_take_up(form.get("username", [""])[0], form.get("password", [""])[0])
            # The setup account of a move signs in with the move token, which
            # the landing then needs no second time.
            if u.get("name") == move.SETUP_ACCOUNT and not settings.get("setup_done"):
                move.keep_setup_token(form.get("password", [""])[0])
        if not u:
            # A beat of delay, so guessing costs something; the message does
            # not say which half was wrong for the same reason the store
            # checks name and password together.
            time.sleep(0.5)
            return self._login_page("Wrong username or password.",
                                    name=form.get("username", [""])[0][:200],
                                    nxt=form.get("next", ["/"])[0][:2000])
        if kept_out(u):
            return self._login_page(MAINTENANCE_SAID, name=form.get("username", [""])[0][:200],
                                    nxt=form.get("next", ["/"])[0][:2000])
        nxt = form.get("next", ["/"])[0]
        nxt = _local_next(nxt)
        # The record of second factors cannot be read: which accounts have
        # one is not known, so the password opens nothing for any of them.
        if mfa.unreadable():
            return self._login_page(FACTORS_UNREADABLE, name=form.get("username", [""])[0][:200], nxt=nxt)
        # A second factor where the account has one, unless this
        # browser was remembered for it; the password alone opens nothing.
        if mfa.enabled(u["uid"]) and not self._trusted_browser(u):
            return self._mfa_page(u, nxt)
        self._signed_in(u, nxt)

    def _cookie(self, name):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v.strip()
        return ""

    def _trusted_browser(self, u):
        """Whether this browser was remembered for this account's second
        factor: its cookie verifies and its id is still on the list."""
        who, tid = purpose_user(self._cookie("bb_trust"), "trust")
        return bool(who and who["name"] == u["name"] and tid and mfa.trusted(u["uid"], tid))

    def _signed_in(self, u, nxt, remember=False, json_answer=False):
        """The session cookie, and with `remember` the browser's own for its
        second factor; then on to `nxt`, or a JSON answer for the passkey's
        fetch."""
        users.touch(u["name"])
        sec = "; Secure" if self._over_tls() else ""
        if not sec:
            tls.plain_sign_in(self._peer())
        cookies = [f"bb_session={make_token(u, self._mint_lid(u))}; Path=/; Max-Age={SESSION_DAYS * 86400}; HttpOnly; SameSite=Strict{sec}",
                   "bb_mfa=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"]
        if remember:
            # Named as Profile's sign-ins are, "Firefox on Linux", so the
            # list of remembered browsers tells them apart in a person's words
            # rather than as the raw User-Agent cut at 80 characters.
            tid, _ = mfa.trust_add(u["uid"], logins.browser_words(self.headers.get("User-Agent", "")))
            cookies.append(f"bb_trust={purpose_token(u, 'trust', mfa.TRUST_DAYS * 86400, tid)}; Path=/; "
                           f"Max-Age={mfa.TRUST_DAYS * 86400}; HttpOnly; SameSite=Strict{sec}")
        body = json.dumps({"ok": True, "next": nxt}).encode() if json_answer else b""
        self.send_response(200 if json_answer else 303)
        if not json_answer:
            self.send_header("Location", nxt)
        for c in cookies:
            self.send_header("Set-Cookie", c)
        if json_answer:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _mfa_page(self, u, nxt, error="", status=200):
        """The second step of signing in, with the cookie that says
        whose it is for ten minutes."""
        body = (LOGIN_HTML
                .replace("<!--TITLE-->", "sign in")
                .replace("<!--SAID-->", "Your second factor")
                .replace("<!--ACTION-->", "/login/2fa")
                .replace("<!--FIELDS-->", MFA_FIELDS)
                .replace("<!--ERR-->", f'<p class="err">{html_escape(error)}</p>' if error else "")
                .replace("<!--NAME-->", html_escape(u["name"], quote=True))
                .replace("<!--NEXT-->", html_escape(nxt or "/", quote=True))
                .replace("<!--PASSKEYS-->", "1" if mfa.passkey_ids(u["uid"]) else "")
                .replace("<!--BANNER-->", featuresoff.banner_html())).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Security-Policy", csp.header(body))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Set-Cookie", f"bb_mfa={purpose_token(u, 'mfa', 600)}; Path=/; Max-Age=600; HttpOnly; SameSite=Strict"
                                       + ("; Secure" if self._over_tls() else ""))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _owes_second_factor(self):
        """Whether a role of this account requires a second factor it has
        not set up."""
        who = self._who() or {}
        uid = users.uid_of(who)
        if who.get("session") or not uid or mfa.enabled(uid):
            return False
        return bool(roles.two_factor_required(users.get(who["name"]) or {}))

    @staticmethod
    def _device_owes(account):
        """Why a person's device is held at the door, or "": a role of the
        account requires a second factor it has not set up."""
        u = users.get((account or {}).get("name") or "") or {}
        uid = users.uid_of(u)
        if not uid or mfa.enabled(uid) or not roles.two_factor_required(u):
            return ""
        return "a role of yours requires two-factor sign-in: set it up on the dashboard first, then sign in here"

    def _two_factor_gate(self, path):
        """True, with the answer written, when a role of this account
        requires a second factor it has not set up: it reaches the
        setup page, its Profile's read and its two-factor actions
        (_profile), and nothing else."""
        if not self._owes_second_factor():
            return False
        if path in ("/login/setup", "/api/profile", "/api/meta", "/logout", "/favicon.ico", "/favicon.svg"):
            return False
        if path.startswith("/api/"):
            self._json({"error": "a role of yours requires two-factor sign-in: set it up first",
                        "two_factor_setup": True}, 403)
            return True
        self.send_response(303)
        self.send_header("Location", "/login/setup")
        self.send_header("Content-Length", "0")
        self.end_headers()
        return True

    def _setup_2fa_page(self):
        """GET /login/setup: an account whose role requires a second factor
        sets one up here before anything else. The page's script
        speaks to /api/profile's two-factor actions, as Profile does."""
        who = self._who() or {}
        body = (LOGIN_HTML
                .replace("<!--TITLE-->", "two-factor sign-in")
                .replace("<!--SAID-->", "Set up two-factor sign-in")
                .replace("<!--ACTION-->", "/login/setup")
                .replace("<!--FIELDS-->", SETUP_2FA_FIELDS)
                .replace("<!--ERR-->", "")
                .replace("<!--NAME-->", html_escape(who.get("name", ""), quote=True))
                .replace("<!--NEXT-->", "/")
                .replace("<!--BANNER-->", featuresoff.banner_html())).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Security-Policy", csp.header(body))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _mfa_keys(self, u):
        """What wrong codes are counted against: the account and the address,
        the one a trusted proxy passes on as wrong passwords are counted
        (_peer): behind a tunnel every visitor shared one socket address, so
        ten wrong codes on any account held everyone's second step."""
        return (f"acct:{u['uid']}", f"addr:{self._peer()}")

    def _mfa_post(self):
        """POST /login/2fa: a code or a recovery code for the account the
        bb_mfa cookie names."""
        form = self._read_form()
        if form is None:
            return None
        u, _ = purpose_user(self._cookie("bb_mfa"), "mfa")
        nxt = form.get("next", ["/"])[0]
        nxt = _local_next(nxt)
        if not u:
            return self._login_page("That sign-in ran out: sign in again.", nxt=nxt)
        if (left := mfa.held(*self._mfa_keys(u))):
            return self._mfa_page(u, nxt, f"Too many wrong codes: try again in {max(1, left // 60)} minutes.", 429)
        code = form.get("code", [""])[0].strip()
        how = ("authenticator" if code and mfa.totp_check(u["uid"], code)
               else "recovery code" if code and mfa.recovery_use(u["uid"], code) else "")
        if not how:
            wait = mfa.missed(*self._mfa_keys(u))
            db.audit(f"user:{u['name']}", "2fa-wrong", u["name"], {"addr": self.client_address[0]})
            time.sleep(0.5 + wait)
            return self._mfa_page(u, nxt, "That code is not right: the one your app shows now, or an unused recovery code.")
        mfa.cleared(f"acct:{u['uid']}")
        db.audit(f"user:{u['name']}", "2fa-signin", u["name"], {"how": how})
        self._signed_in(u, nxt, remember=form.get("remember", [""])[0] == "1")

    def _mfa_passkey(self):
        """POST /login/passkey: the passkey's challenge, then its answer, for
        the account the bb_mfa cookie names."""
        req = self._read_json()
        if req is None:
            return None
        u, _ = purpose_user(self._cookie("bb_mfa"), "mfa")
        if not u:
            return self._json({"error": "that sign-in ran out: sign in again"}, 401)
        if (left := mfa.held(*self._mfa_keys(u))):
            return self._json({"error": f"too many wrong tries: try again in {max(1, left // 60)} minutes"}, 429)
        if req.get("action") == "challenge":
            return self._json({"challenge": mfa.challenge(u["uid"], "get"), "ids": mfa.passkey_ids(u["uid"])})
        nxt = str(req.get("next") or "/")
        nxt = _local_next(nxt)
        if not mfa.passkey_check(u["uid"], self._origin(), str(req.get("id") or ""), req.get("client"),
                                 req.get("auth"), req.get("sig")):
            mfa.missed(*self._mfa_keys(u))
            db.audit(f"user:{u['name']}", "2fa-wrong", u["name"], {"addr": self.client_address[0], "how": "passkey"})
            return self._json({"error": "that passkey did not prove this account"}, 403)
        mfa.cleared(f"acct:{u['uid']}")
        db.audit(f"user:{u['name']}", "2fa-signin", u["name"], {"how": "passkey"})
        self._signed_in(u, nxt, remember=req.get("remember") is True, json_answer=True)

    def _origin(self):
        """The page's origin as its browser said it, for a passkey: Origin
        when it names this Host, else the Host the request came to."""
        host = self.headers.get("Host", "")
        o = self.headers.get("Origin", "")
        if o and urllib.parse.urlsplit(o).netloc == host:
            return o
        proto = self.headers.get("X-Forwarded-Proto", "") or (
            "https" if type(self.connection).__name__ == "SSLSocket" else "http")
        return f"{proto}://{host}"

    def _ws_cross_origin(self):
        """Why a websocket asked for from a page of another origin is
        refused, or "". A browser sends the sign-in cookie with a
        websocket from any page of the same site (another of its
        hostnames, an app this install routes), so a terminal's socket is
        opened only by a page of this origin. A client that sends no
        Origin (a tool with a token) is not a page."""
        o = self.headers.get("Origin", "")
        if not o:
            return ""
        hosts = {self.headers.get("Host", ""), self.headers.get("X-Forwarded-Host", "")} - {""}
        if urllib.parse.urlsplit(o).netloc in hosts:
            return ""
        return f"a terminal opens from this dashboard's own page, not from {o}"

    def _over_tls(self):
        """Whether the browser reached this over TLS: ended here, or by a
        proxy in front that says so (X-Forwarded-Proto: https), where the
        cookie went out without Secure and so rode any plain request to the
        same name. A client that sends the header itself over plain HTTP
        only marks its own cookie Secure, which its browser then declines
        to keep: nobody's sign-in but its own."""
        return tls.over_tls(self.connection) or \
            self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower() == "https"

    def _post_cross_site(self):
        """Why a POST signed in by the browser's cookie is refused as sent by
        a page of another origin, or "". SameSite=Strict keeps the
        cookie from other sites, not from another origin of the same site
        (an app this install routes, another of its hostnames), whose page
        could post a form here as whoever is signed in. The browser's own
        Sec-Fetch-Site says where the request came from whatever a proxy did
        to the Host; where it is not sent, the Origin is held to the Host as
        a terminal's socket is. A client with a token of its own (an
        Authorization header) is not a page."""
        # ...one the header itself signs in, that is: any other scheme falls
        # through to the cookie, and is a page's request like any.
        if self.headers.get("Authorization", "").startswith(("Bearer ", "Basic ")):
            return ""
        site = self.headers.get("Sec-Fetch-Site", "")
        if site in ("cross-site", "same-site"):
            return "a change is asked for from this dashboard's own page, not from another site's"
        if not site and self._ws_cross_origin():
            return f"a change is asked for from this dashboard's own page, not from {self.headers.get('Origin', '')}"
        return ""

    def _get_cross_site(self):
        """The same for a read of /api/: some reads do things (a
        bundle packed, a key marked backed up, a probe queued on a node),
        and another origin of the same site, which the cookie is sent to,
        could have a signed-in browser ask for one. A page of this origin
        says same-origin, an address typed or a bookmark says none, and a
        client with its own token is not a page. A browser sends
        Sec-Fetch-Site only over https or to localhost: where it is not
        sent, an Origin or a Referer that is there is held to the Host, as a
        change's is."""
        # ...one the header itself signs in, that is: any other scheme falls
        # through to the cookie, and is a page's request like any.
        if self.headers.get("Authorization", "").startswith(("Bearer ", "Basic ")):
            return ""
        site = self.headers.get("Sec-Fetch-Site", "")
        if site in ("cross-site", "same-site"):
            return "this is read by this dashboard's own page, not by another site's"
        if not site and (self._ws_cross_origin() or self._referer_elsewhere()):
            return "this is read by this dashboard's own page, not by another site's"
        return ""

    def _sign_in_elsewhere(self):
        """Whether a sign-in was posted by a page that is not this
        dashboard's own: the browser's word where it sends it, and where it
        does not (plain http, which an install with no hostname serves) the
        Origin held to the Host, as a change's is. A cross-origin POST
        always carries one, `null` among them; a client that sends none (the
        app, a tool) is not a page."""
        site = self.headers.get("Sec-Fetch-Site", "")
        return site in ("cross-site", "same-site") or bool(not site and self._ws_cross_origin())

    def _sign_out_elsewhere(self):
        """The same for the sign-out's link followed from another site's
        page: the browser's word, or a Referer that is not of this Host
        where it sends none."""
        site = self.headers.get("Sec-Fetch-Site", "")
        return site in ("cross-site", "same-site") or (not site and self._referer_elsewhere())

    def _referer_elsewhere(self):
        """Whether the request names, as its Referer, a page that is not of
        the Host it came to. No Referer says nothing either way: an address
        typed, a bookmark, a tool."""
        ref = self.headers.get("Referer", "")
        if not ref:
            return False
        hosts = {self.headers.get("Host", ""), self.headers.get("X-Forwarded-Host", "")} - {""}
        return urllib.parse.urlsplit(ref).netloc not in hosts

    def _logout(self):
        # The browser's sign-in is over: its row goes, so its
        # person's tokens are used no more unless they are signed in
        # elsewhere.
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "bb_session":
                u = token_user(v.strip())
                if u and u.get("lid"):
                    logins.drop(users.uid_of(u), u["lid"])
        self.send_response(302)
        self.send_header("Location", "/login")
        # The cookie is cleared for a browser that sent one. A request that
        # came with none has no sign-in here to end, and one made by another
        # site's page never carries it: clearing it then signed a visitor
        # out from any page that could make their browser ask.
        if any(part.strip().partition("=")[0] == "bb_session" for part in self.headers.get("Cookie", "").split(";")):
            self.send_header("Set-Cookie",
                             "bb_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _node_scope(self, areas=("nodes",)):
        """Node ids this account may look at, or None for "no restriction".

        An account that may change a node is shown the registry, which is what
        the Nodes page is. One that may not is shown only the machines its own
        projects build on, so every node-shaped surface is a window on its own
        work rather than an inventory of the box.

        Used by the listing AND by the two endpoints that read a node's
        contents. Scoping the picker alone would have been theatre: `?node=`
        is a string in a URL, and the answer is what actually carries the
        other projects' names (roadmap #27).
        """
        me = self._who()
        # Read on every node is the registry too, and Read on named
        # nodes those besides its projects'; an administrator's answer is
        # as it was, and a session's is its own space's nodes
        # (session_nodes). `areas` are the ones the read is
        # about: the Nodes listing is the Nodes page's alone, and a node's
        # contents (its toolchains, its Library) are Install's and
        # Configure's as well, so a role holding either reaches the nodes it
        # holds them on there (an Install role on
        # every node with no space of its own was shown none).
        if users.is_admin(me or {}):
            return None
        if (me or {}).get("session"):
            return session_nodes(me)
        lim = set()
        for area in areas:
            if not roles.level_of(me or {}, area):
                continue
            got = roles.nodes_for(me or {}, area)
            if got is None:
                return None
            lim |= set(got)
        if not users.may(me, "node") and not lim:
            return None
        want = set(lim)
        for name in project_names(me):
            pr = prefs.get(name)
            want.update([pr["node"], *(pr.get("nodes") or [])])
        want.discard("")
        return want

    def _node_asked(self, nid):
        """Resolve and check a `?node=` for this account.

        Returns (node_id, error). An account with no restriction gets what it
        asked for, "" included, which is "the default node" and predates the
        picker. A restricted one must land on a node one of its own projects
        builds on, and when it named none, the first of those, because its
        picker only ever offered those anyway.
        """
        scope = self._node_scope(("nodes", "install", "configure"))
        if scope is None:
            return nid, None
        if not scope:
            return "", "none of your spaces builds on a node"
        if not nid:
            return sorted(scope)[0], None
        if nid not in scope:
            return "", "not a node one of your spaces builds on"
        return nid, None

    def _nodes_for(self, rows):
        scope = self._node_scope()
        rows = rows if scope is None else [n for n in rows if n["id"] in scope]
        # Which of each node's runners has a token stored: asked of the
        # helper once, which names slots and never a token.
        tokens = runners.tokens() if any(n.get("kind") == "agent" for n in rows) else {}
        me = self._who() or {}
        for n in rows:
            if n.get("kind") == "agent":
                n["runner_tokens"] = sorted(tokens.get(n["id"], set()))
            # What this account may do to it, so the page leaves a
            # node it may only read without its controls.
            n["may"] = "read" if users.may_instance(me, "nodes-write", n["id"]) else "write"
            n["areas_may"] = {a: "write" if users.is_admin(me) or me.get("session")
                              else roles.level_of(me, a, node=n["id"]) for a in sorted(roles.NODE_AREAS)}
            # ...and to each of its runners, and whether it may add one: ""
            # for a runner it may not read, which the page leaves out.
            if n.get("kind") == "agent":
                slots = set(nodes.runners_of(n)) | {r.get("slot") for r in nodes.runners_reported(n) if r.get("slot")}
                n["runner_may"] = {sl: _runner_level(me, f"{n['id']}/{sl}") for sl in sorted(slots)}
                n["runner_new"] = users.may_instance(me, "runner", "") == ""
        # Whether THIS account's Claude login has been given to each node,
        # answered here rather than by handing the page a uid to compare
        # against: the grant list is every account that has one, which is
        # nobody else's business to read off a row.
        return rows

    def _area_read_why(self, area, project=None, me=None):
        """Why this person may not READ `area` (an area without
        Read is not shown, and its views are refused), or "". A session sees
        its own project's through its own routes, and the account behind it
        is held by users.may; an administrator reads everything."""
        me = me if me is not None else (self._who() or {})
        if me.get("session") or users.is_admin(me):
            return ""
        if roles.level_of(me, area, project, users.may_work):
            return ""
        label = next((a[1] for a in roles.AREAS if a[0] == area), area)
        return (f"your roles give no {label} Read" + (f" on {project}" if project else "")
                + ": an administrator gives a role that holds it")

    def _term_refused(self, rest, me=None, opened=False):
        """A sentence when this account may not have the terminal it is asking
        for, and "" when it may. `opened` is the question about a terminal
        that is open already: who may, and nothing of where it runs.

        Two rules, and they apply to different people.

        A Claude session is a write, the most write-shaped thing on the page,
        so it needs a project the account has actually taken on, whoever
        they are. An administrator is shown every project and works on the
        ones on their own list (users.may_work), so this is where that bites
        for them.

        And an account with no `terminal` right gets nothing else at all: not
        a shell, not somebody else's Claude, and not a project it cannot see.
        A read-only terminal pointed at another session is a way to WATCH one,
        which is the hole this closes rather than opens.

        `me` is the account to ask about when it is not the request's own:
        a node's bb-tty asking for the account a session token was minted
        for (_tty_grant).
        """
        me = me or self._who()
        arg = _term_arg(rest)
        if arg.startswith("ctr:"):
            return self._ctr_refused(arg, me)
        if arg.startswith("log:ctr:"):
            return self._ctr_log_refused(arg, me)
        if arg.startswith("vm:"):
            return self._vm_con_refused(arg, me, placed=opened)
        if agents.of_arg(arg)[0]:
            project = agents.project_of_arg(arg)
            # An agent the project's settings switched off starts nothing
            # there, whoever asks.
            ag = agents.of_arg(arg)[0]
            if ag.id in ((prefs.get(project) or {}).get("agents_off") or []):
                return f"{project}'s settings do not allow {ag.name} sessions: its Agents may section says which agents may run"
            # A project of several repositories has one session, on its
            # first repository, working in all of them: a second on
            # another would share its worktrees.
            key = repos.project_of(project)
            first = (repos.members(key) or [""])[0] if key else ""
            if first and project != first:
                return (f"{registry.label(project)} is a repository of {registry.label(key)}, whose sessions "
                        f"start on {registry.label(first)} and work in every repository of it")
            # Terminal Read is the shielded Claude console; without it there
            # is no terminal on the project at all.
            return users.may(me, "claude", project) or self._area_read_why("terminal", project, me)
        # A shell in a space's tree asks Terminal on that space; one on no
        # space reaches every space's trees, Terminal Everywhere
        # (asked of no space, a grant on one opened shells in
        # every other).
        project = _arg_project(arg)
        return users.may(me, "terminal", project) if project else users.may(me, "terminal-any")

    def _term_ro(self, me, arg):
        """Whether the terminal `arg` names opens read-only for `me`: no
        Terminal Write on the space it is about, or Everywhere for one about
        none (it was asked of no space, so a grant on one made every
        space's agent sessions writable)."""
        project = _arg_project(arg)
        return bool(users.may(me, "terminal", project) if project else users.may(me, "terminal-any"))

    def _vm_con_refused(self, arg, me, screen=False, placed=False):
        """A sentence when this account may not open the console of the VM a
        vm: argument names, "" when it may: a person with a shell and
        VMs Write on its project, or an administrator; an administrator alone
        when the project's Make VMs is deny; the VM running now. Its Screen
        (`screen`) asks the same of the account, and nothing of the node's
        terminal, which it does not open; neither does the question about a
        console that is open already (`placed`), whose relay ends it when
        the VM or its node goes."""
        m = _ARG_VM.match(arg)
        if not m:
            return "not a VM's console: vm:PROJECT:NAME"
        project, name = m.groups()
        no_shell = users.may(me, "terminal", project)
        if no_shell:
            return no_shell
        if not users.is_admin(me):
            why = users.may(me, "vms-write", project)
            if why:
                return why
            if (prefs.get(project) or {}).get("makevms") == "deny":
                return (f"{project}'s Make VMs is deny, so its VMs' {'screens' if screen else 'consoles'} "
                        "are an administrator's")
        if screen or placed:
            return ""
        t = vm_target(project, name)
        return t["why"] if t["where"] == "refused" else ""

    def _ctr_refused(self, arg, me):
        """A sentence when this account may not open a shell in the container
        a ctr: argument names, and "" when it may:
        a person with a shell who may run that container, which is
        its project's account or an administrator, as for Start and Stop on
        the Containers page; an administrator alone when the project's Agents may:
        Run its container is Deny; and the container one of the instance's
        running ones, asked of its daemon now, never taken from the URL."""
        def owned(name, inst):
            owner = _ctr_owner(name, inst)
            if users.is_admin(me):
                return ""
            if not owner:
                return f"{name} belongs to no space, so its shell is an administrator's"
            why = users.may(me, "write", owner)
            if why:
                return why
            if (prefs.get(owner) or {}).get("devbuild") == "deny":
                return (f"{owner}'s Agents may: Run its container is Deny, so a shell in its containers "
                        "is an administrator's")
            return ""
        return self._ctr_checks(_ARG_CTR.match(arg), me, "not a container's terminal: ctr:NAME:INSTANCE:CONTAINER",
                                "terminal", owned, shell=True)

    def _pod_refused(self, arg, me):
        """A sentence when this account may not open a shell in the pod a
        pod: argument names, and "" when it may: a container's Shell's rule
        on the pod's repository, a person who may deploy and
        work there, and an administrator alone where its Agents may: Run its
        container is Deny. A session never; it has aerie k8s."""
        m = _ARG_POD.match(arg)
        if not m:
            return "not a pod's shell: pod:REPOSITORY:ENVIRONMENT:POD"
        if (me or {}).get("session"):
            return "a shell in a pod is a person's"
        repo = m.group(1)
        why = users.may(me, "deploy", repo) or users.may(me, "write", repo)
        if why:
            return why
        if not users.is_admin(me) and (prefs.get(repo) or {}).get("devbuild") == "deny":
            return f"{repo}'s Agents may: Run its container is Deny, so a shell in its pods is an administrator's"
        return ""

    def _pod_shell(self, arg, dims):
        """/termws?arg=pod:...: a shell in a pod, the dock's socket
        spliced to the API's exec by kubeexec, signed in as the
        environment's deployer; asked again every few seconds and ended
        when it is no longer allowed. Audited."""
        no = self._pod_refused(arg, self._who())
        if not termws.upgrade(self):
            return self._json({"error": no or "a websocket is asked for here"}, 403 if no else 400)
        if no:
            return termws.close(self.connection, no)
        m = _ARG_POD.match(arg)
        key = repos.key_of(m.group(1))
        t, why = kubeview.exec_target(key, m.group(2))
        if not t:
            return termws.close(self.connection, why)
        try:
            up, rest = kubeexec.open_exec(t["access"], t["token"], t["namespace"], m.group(3), m.group(4) or "",
                                          dims["cols"], dims["rows"])
        except ValueError as e:
            return termws.close(self.connection, str(e))
        db.audit(self._principal(), "kube-shell", key, {"env": m.group(2), "pod": m.group(3)})
        who_raw = self._who_raw()

        def alive():
            if kept_out(who_raw):
                return "the controller is in maintenance mode"
            return self._pod_refused(arg, self._who())
        return kubeexec.splice(self.connection, up, rest, alive)

    def _ctr_log_refused(self, arg, me):
        """A sentence when this account may not follow the log of the
        container a log:ctr: argument names, and "" when it may: as the
        Containers page's Log reads it (docker-write, and the container's
        project on the account's list), the container one of the instance's
        running ones now."""
        return self._ctr_checks(_ARG_LOGCTR.match(arg), me, "not a container's log: log:ctr:NAME:INSTANCE:CONTAINER",
                                "docker-read", lambda name, inst: self._not_on_list(me, _ctr_owner(name, inst)))

    def _ctr_may(self, me, action, owner, nid=""):
        """Whether `me` may do `action` (docker-read for a log, terminal for a
        shell, docker-write) on a container of the space `owner`, asked of
        that space (asked of none, a grant on any
        space reached every container): one of AerieOS's own is a service,
        Configure on its node `nid` as starting and stopping it ask (asked
        of every node, a person who held Configure on the one node could
        start its services and not read their logs), on every node where
        none is known; one of no space asks the area Everywhere."""
        if owner == devapp.SYSTEM:
            return users.may_node(me, "configure", nid) if nid else users.may_instance(me, "configure", "")
        if owner and registry.is_project(owner):
            return users.may(me, action, owner)
        return users.may(me, "containers-read" if action == "docker-read" else "docker-any")

    def _ctr_checks(self, m, me, said, may, owned, shell=False):
        """What a container's shell and its log are both asked, in the one
        order, a sentence at the first that fails and "" when none does: the
        argument's shape (`m` its match, `said` the sentence when it has
        none), the permission `may` on the account, the instance on record
        here, `owned(name, inst)` (the caller's own rule about the
        container's project, a sentence or ""), a machine its daemon is
        reached from (ctr_target), for a shell one that opens a shell in a
        container, and the container one of the instance's running ones
        now."""
        if not m:
            return said
        name, inst, ctr = m.groups()
        if inst not in (devapp.instances(name) or []):
            return f"no instance {inst} of {name} on record here"
        owner = _ctr_owner(name, inst)
        why = self._ctr_may(me, may, owner, devapp.instance_node(name, inst) or "" if owner == devapp.SYSTEM else "")
        if why:
            return why
        why = owned(name, inst)
        if why:
            return why
        t = ctr_target(name, inst)
        if t["where"] == "refused":
            return t["why"]
        if shell and t.get("no_shell"):
            return t["no_shell"]
        if ctr not in devactions.running_names(name, inst):
            return f"{ctr} is not a running container of {devapp.pname(name, inst)} now"
        return ""

    def _claude_held(self, rest, me=None, opened=False):
        """A sentence when this account may not open the Claude session it is
        asking for, and "" when it may. `opened` is the question about a
        terminal that is open already: what holds a start (its slot, its
        node's agent) is not asked of a session that has started.

        More than one conversation per project is allowed now (roadmap #24),
        and each works in a tree of its own, so they cannot overwrite each
        other. What is refused instead is a SECOND SESSION ON ONE ANTHROPIC
        ACCOUNT. Two dashboard accounts signed in to the same Anthropic login
        would share its limits and make whose-work-is-whose unanswerable, and
        the check is a real one rather than a guess: the node that signed each
        account in reported which Anthropic account it was, and that record is
        what this compares.

        Enforced HERE and not only in the page, for the reason bb-tty's own
        header gives about the lock file: a rule only the UI honors is a
        suggestion, because a terminal's URL can be asked for directly.
        """
        arg = _term_arg(rest)
        me = me or self._who()
        uid = users.uid_of(me)
        # A held start: no agent session runs until Start is
        # pressed on This controller; a shell is a person's and still opens.
        if held.is_held() and agents.of_arg(arg)[0]:
            return held.said()
        # No author, no terminal: every project is a repository, a commit
        # with no name and email behind it is one git refuses halfway through
        # the work, and a shell is where git is typed. bb-tty asks the same
        # question on the node, from the same answer (aerie settings --json's
        # git_ready). Asked WITH the project this terminal is for, so an
        # author set for one repository alone opens a session there.
        # claude:<project>[:r:<id>] and sh:<n>:<project> put it in different
        # places, so the shape decides rather than a fixed index.
        bits = arg.split(":")
        is_agent = agents.of_arg(arg)[0] is not None
        want = (bits[1] if is_agent and len(bits) > 1
                else bits[2] if arg.startswith("sh:") and len(bits) > 2 else "")
        if uid and (arg == "shell" or arg.startswith("sh:") or is_agent) \
                and not users.git_ready(me, want):
            return (f"{me['name']} has no name and email for commits yet: set them on your "
                    "Profile (the gear in the header), or for one space in its settings "
                    "dialog, and open this again")
        if not is_agent:
            return ""
        project = agents.project_of_arg(arg)
        # A project whose map is still building (mapping.py): its first
        # session waits the few seconds, so its first question about the
        # tree is answered from an index rather than by building one. The
        # button carries the same sentence, and this is the check behind it.
        if mapping.held(project):
            return mapping.held(project)
        if not uid or not project or opened:
            return ""                     # not an account: nothing to scope
        why = slot_held(project, uid, arg)
        if why:
            return why
        # The conversation this start resumes is this session's from here,
        # before its first prompt says so: so Resume shows it running and a
        # second start of it is refused meanwhile; a fresh start is in none.
        # Of a start alone: the same argument opens a tab onto a session
        # that runs already (the page loaded again, a second device, a
        # socket that came back), and what that one is in is its last
        # prompt's word. Cleared on every such tab, a running session's
        # conversation was offered under Resume until its next prompt. A
        # start in a slot whose ended session is still in the rows (a few
        # seconds) keeps that one's until its own first prompt.
        ag0 = agents.of_arg(arg)[0]
        slot0 = agents.slot_of_arg(arg)
        if not any(ag == ag0.id and n == slot0 for ag, n, _s in my_agent_sessions(project, uid)):
            m = _ARG_RESUME.search(arg)
            if m:
                agent_conv_set(project, uid, ag0.id, slot0, m.group(1))
            else:
                agent_conv_clear(project, uid, ag0.id, slot0)
        t = session_target(project, claude=True, node=_arg_node(arg), uid=uid)
        if t["where"] != "node":
            return ""
        # The agent on that node first (nodeagents.py): its pack's job
        # running there holds the start, and so does a store that does not
        # hold it. An argument that names no agent is the unnamed one's.
        ag = agents.of_arg(arg)[0] or agents.default()
        if ag is None:
            return "no coding agent is installed: install one from the Library first"
        return nodeagents.start_hold(project, t["id"], ag.id) or ""

    def _agent_slot(self, req):
        """POST /api/agent/slot {project, agent, conv?}: the slot a session
        this account is about to start takes (slot_take), asked before its
        tab opens so two starts a moment apart get two slots; whoever has
        the Terminal right on the project."""
        a = agents.get(field(req, "agent").strip())
        project = field(req, "project").strip()
        # A 400, never a 404: to a client built before or after this route
        # (the phone app), not found means the controller has no such ask.
        if a is None or not registry.is_project(project):
            return self._json({"error": "no such space or coding agent"}, 400)
        # Its Terminal right on the space: what the session's own terminal
        # asks besides (the space taken on, an author for its commits, the
        # agent on its node) is asked when the tab opens on the slot.
        if self._refused("terminal", project):
            return None
        return self._json(*slot_take(project, users.uid_of(self._who()), a.id, field(req, "conv").strip()))

    def _scoped_arg(self, rest, node=False, nid=""):
        """Stamp the terminal's argument with the account that asked for it.

        bb-tty runs with the words `?arg=` carries, so this is where a
        terminal learns whose it is: the account is taken from the credential
        this request already proved and any `u:` the BROWSER sent is thrown
        away first. Trusting the browser's would make the whole thing a
        suggestion: one edited URL and you are in somebody else's home with
        their Claude login (roadmap #26).

        A request with no account behind it is left alone rather than
        refused. bb-tty reads that as the box's own home and the unprefixed
        session names, which is what every terminal got before accounts.
        """
        head, sep, query = rest.partition("?")
        if not sep or "arg=" not in query:
            return rest
        me = self._who()
        uid = users.uid_of(me)
        out = []
        for kv in query.split("&"):
            k, eq, v = kv.partition("=")
            if k == "arg" and eq:
                want = _ARG_NODE.sub("", _ARG_OWNER.sub("", urllib.parse.unquote_plus(v)))
                v = urllib.parse.quote(f"u:{uid}:{want}" if uid else want,
                                       safe="")
                out.append(f"{k}{eq}{v}")
                # Going to a NODE (roadmap #24), two more: the account's
                # name, since the node has no users.json to look one up in,
                # and a session token for the project, since only this
                # container's key can mint one. Each ?arg= is one more of
                # bb-tty's arguments, and bb-tty takes them only
                # in the shapes it expects. The token is the same scoped
                # one the launcher would have minted here (one project,
                # user rights, an expiry), never the account's credential.
                project = _arg_project(want)
                if node and uid and project:
                    # ...and that node is one this pair's token was given to,
                    # whose heartbeat may then be handed a fresh one.
                    sessionsasked.note(nid, uid, project)
                    out.append("arg=" + urllib.parse.quote(
                        f"tok:{users.mint_session(project, uid=uid)}", safe=""))
                    out.append("arg=" + urllib.parse.quote(
                        f"name:{me.get('name', '')}", safe=""))
                    # The owner keeps the project directory on the node as
                    # here (session_dir in lib/common.sh says why), and the
                    # node has no store to know who that is.
                    if me.get("role") == "owner":
                        out.append("arg=owner%3A1")
                continue
            out.append(f"{k}{eq}{v}")
        return head + "?" + "&".join(out)

    VENDOR = {"xterm.js": "text/javascript; charset=utf-8", "addon-fit.js": "text/javascript; charset=utf-8",
              "xterm.css": "text/css; charset=utf-8"}

    def _vendor(self, name):
        """The page's vendored libraries, by name from a fixed list,
        never a general file server."""
        if name not in self.VENDOR:
            return self._json({"error": "not found"}, 404)
        return self._static("vendor/" + name, self.VENDOR[name])

    def _novnc(self, rest):
        """noVNC's files (the page and the RFB client it imports), as the
        image fetched them; nothing outside its directory."""
        root = Path(os.environ.get("AERIE_NOVNC_DIR", "/opt/aerieos/novnc")).resolve()
        target = (root / urllib.parse.unquote(rest)).resolve()
        if root not in target.parents or not target.is_file():
            return self._json({"error": "not part of noVNC" if root.is_dir() else
                               "noVNC is not in this image, so a VM's screen cannot open here"}, 404)
        ctype = {".js": "text/javascript", ".html": "text/html", ".css": "text/css", ".svg": "image/svg+xml",
                 ".png": "image/png", ".ico": "image/x-icon"}.get(target.suffix, "application/octet-stream")
        body = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=3600")
        self.send_header("X-Content-Type-Options", "nosniff")
        # Framed by the dashboard alone, and its client's socket to this
        # dashboard alone: a link naming another host showed somebody's VNC
        # server inside this origin.
        if target.suffix == ".html":
            self.send_header("Content-Security-Policy", "frame-ancestors 'self'; connect-src 'self'; base-uri 'self'; "
                                                        "form-action 'self'; object-src 'none'")
        self.end_headers()
        self.wfile.write(body)
        return None

    def _screen_proxy(self):
        """/screen/ws?vm=PROJECT/NAME: the browser's noVNC relayed to
        the VM's node, whose agent opens the VM's VNC on its loopback. Seeing
        a screen is driving the machine, so it takes what the VM's Console
        takes of the account (_vm_con_refused), asked again every few
        seconds, and a screen no longer allowed is ended as a terminal is;
        the request upstream carries this controller's signature for that VM
        and this minute, keyed with the node's token hash."""
        if self._ws_refused():
            return None
        q = self._q()
        project, _, name = str((q.get("vm") or [""])[0]).partition("/")
        if not registry.is_project(project):
            return self._json({"error": f"no space called {project}"}, 404)
        if self._refused("vms-write", project):
            return None
        rec = next((v for v in vms.view([project]) if v.get("name") == name), None)
        if not rec:
            return self._json({"error": f"{project} has no VM called {name}"}, 404)
        arg = f"vm:{project}:{name}"
        if (why := self._vm_con_refused(arg, self._who(), screen=True)):
            return self._json({"error": why}, 403)
        who_raw = self._who_raw()

        def ended():
            return kept_out(who_raw) or bool(self._vm_con_refused(arg, self._who(), screen=True))
        host, key = nodes.route_host(rec["node"]), nodes.screen_key(rec["node"])
        if host and not key:
            return self._json({"error": nodes.relay_unheard(rec.get("node_name"))}, 503)
        if not host:
            return self._json({"error": f"{rec.get('node_name')} cannot be reached for a screen"}, 503)
        t = int(time.time())
        # Over TLS to the certificate the node reported, and signed with a
        # value of this request's own where the node takes one once.
        relay, rt = nodes.relay_of(rec["node"]), termws.relaytls()
        nonce = os.urandom(12).hex() if relay["once"] else ""
        sig = hmac.new(key.encode(), f"{rt.subject(rec['domain'], nonce)}.{t}".encode(), hashlib.sha256).hexdigest()
        try:
            up = rt.connect(host, SCREEN_PORT, relay["pin"], timeout=5)
        except rt.Refused as e:
            return self._json({"error": f"{rec.get('node_name')}: {e}"}, 502)
        except OSError:
            return self._json({"error": f"{rec.get('node_name')} did not answer on {host}:{SCREEN_PORT}: "
                                        "its agent opens that port to this controller once it is updated"}, 502)
        up.settimeout(None)
        lines = [f"GET /ws?vm={rec['domain']}&t={t}&s={sig}{'&n=' + nonce if nonce else ''} HTTP/1.1", f"Host: {host}:{SCREEN_PORT}"]
        for k, v in self.headers.items():
            if k.lower() in ("upgrade", "connection", "sec-websocket-key", "sec-websocket-version",
                             "sec-websocket-protocol"):
                lines.append(f"{k}: {v}")
        self.close_connection = True
        down = self.connection
        # On its row while it lasts: who else has the Screen.
        here = vms.present(f"{project}/{name}", "screen", (self._who() or {}).get("name") or self._principal(),
                           users.uid_of(self._who() or {}) or "")
        try:
            up.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
            self.wfile.flush()
            sel = selectors.DefaultSelector()
            sel.register(up, selectors.EVENT_READ, down)
            sel.register(down, selectors.EVENT_READ, up)
            check = time.monotonic() + termws.CHECK_S
            while True:
                for k, _ in sel.select(timeout=termws.CHECK_S):
                    data = k.fileobj.recv(65536)
                    if not data:
                        return None
                    k.data.sendall(data)
                if time.monotonic() >= check:
                    check = time.monotonic() + termws.CHECK_S
                    if ended():
                        return None
        except OSError:
            return None
        finally:
            vms.gone(here)
            up.close()

    def _term_decide(self, rest0, opened=None):
        """Whether this terminal may open and where it runs:
        (target, vm match, None), or (None, None,
        (why, status)). `rest0` is the path after the prefix, ?arg= and all.
        `opened` is the target of a terminal that is open already, asked
        again while it lasts: who may have it is asked, and where it runs
        is the place it opened, so a node's late heartbeat, a sync or an
        update's hold ends no terminal whose relay is up, and nothing is
        asked of tmux."""
        refused = self._term_refused(rest0, opened=bool(opened))
        if refused:
            return None, None, (refused, 403)
        held = self._claude_held(rest0, opened=bool(opened))
        if held:
            # 409, not 403: nothing is wrong with the credential, the thing
            # asked for is taken. The name is the whole value of the record:
            # "somebody else has it" tells you nothing you can act on.
            return None, None, (held, 409)
        # Where this terminal lives (roadmap #24, phase 10b): a project bound
        # to a node whose session half is up opens on THAT machine (the
        # same bb-tty, with the account and its token stamped into its
        # words), and everything else opens here. session_target says why a node cannot take one, and the
        # row's button carries the same sentence.
        # A SHELL is this container's own and always has been: a tree to look
        # at, the linters, git. Only a CLAUDE session needs a node, because
        # only Claude is the thing this container does not carry, so the
        # question is asked about a claude: argument and about nothing else.
        arg0 = _term_arg(rest0)
        # ...and a container's shell is where its container is.
        ctr = _ARG_CTR.match(arg0)
        vmm = _ARG_VM.match(arg0)
        target = opened or (
            ctr_target(ctr.group(1), ctr.group(2)) if ctr else vm_target(*vmm.groups()) if vmm else
            session_target(_arg_project(arg0),
                           claude=agents.of_arg(arg0)[0] is not None,
                           node=_arg_node(arg0),
                           uid=users.uid_of(self._who() or {}) or ""))
        if target["where"] == "refused":
            return None, None, (target["why"], 503)
        # A VM's Console is one person's at a time:
        # anybody else is refused while it is held, unless the project's
        # owner or an administrator took it over a moment ago.
        if vmm:
            vkey, my_uid = f"{vmm.group(1)}/{vmm.group(2)}", users.uid_of(self._who() or {}) or ""
            held = vms.holders(vkey, "console", but=my_uid)
            if held and not vms.may_take(my_uid, vkey):
                return None, None, (f"{', '.join(w for _, w in held)} has {vmm.group(2)}'s Console open, and it is "
                                    "one person's at a time. Its Screen can be shared, or ask them; the "
                                    "space's owner or an administrator can take it over.", 409)
        # A terminal on the controller itself, switched off for this install:
        # what a node runs is the node's, and stays.
        if target["where"] != "node" and (why := featuresoff.sentences().get("shell")):
            return None, None, (why, 403)
        # A shell on this controller is an administrator's:
        # it runs as the dashboard's own account, which reads every
        # space's tree and what unseals the install's secrets, and could write
        # what a start runs as root. Anyone else's shell opens on a node; a
        # read-only view runs nothing and is not held to it.
        me = self._who() or {}
        if target["where"] == "local" and not ctr and not vmm and not users.is_admin(me) \
                and not self._term_ro(me, arg0):
            proj = _arg_project(arg0)
            return None, None, ((f"{roles.shown(proj)} has no node to open its shell on, and a shell on this controller is "
                                 "an administrator's: pick a node in the space's settings") if proj else
                                "a shell on this controller is an administrator's", 403)
        return target, vmm, None

    def _term_page(self, raw, tag):
        """The page a terminal of its own is drawn on, with the look its
        person saved (Profile, Your terminal) and their scheme: said with the
        page, so it opens in them, on a phone's app as in a window. Part of
        the page's tag, so a look saved is not met by a kept page."""
        keep = users.prefs(self._who())
        table = json.dumps({"term": keep.get("term") or {}, "theme": keep.get("theme", ""), "mode": keep.get("mode", "")},
                           separators=(",", ":")).replace("<", "\\u003c").encode()
        return (raw.replace(b"<!--LOOK-->", b'<script type="application/json" id="termLook">' + table + b"</script>", 1),
                f'{tag[:-1]}-{hashlib.sha256(table).hexdigest()[:8]}"')

    def _term_own(self):
        """/termws?arg=...&cols=&rows=: AerieOS's own terminal, a
        websocket the page and the Android app open
        directly. Decided by _term_decide and _scoped_arg; a refusal is the
        socket closing with why. On this controller bb-tty runs in a pty
        here; on a node the socket is carried to its screen relay's /term,
        signed. Every few seconds the decision is asked again, and a
        terminal no longer allowed is ended (step 9)."""
        query = urllib.parse.urlsplit(self.path).query
        q = urllib.parse.parse_qs(query)
        args = "?" + "&".join(f"arg={urllib.parse.quote(a, safe='')}" for a in q.get("arg", []))
        dims = {k: termws.term()._dim((q.get(k) or [""])[0], d) for k, d in (("cols", 80), ("rows", 24))}
        if self._ws_refused():
            return None
        if (odd := term_args_refused(q.get("arg", []))):
            return self._json({"error": odd}, 400)
        # A log, read-only and followed: no program runs.
        if _term_arg(args).startswith("log:"):
            return self._log_own(_term_arg(args), args, dims)
        # A shell in a pod: the controller is the cluster's client.
        if _term_arg(args).startswith("pod:"):
            return self._pod_shell(_term_arg(args), dims)
        target, vmm, no = self._term_decide(args)
        if not termws.upgrade(self):
            return self._json({"error": no[0] if no else "a websocket is asked for here"}, no[1] if no else 400)
        down = self.connection
        if no:
            return termws.close(down, no[0])
        if target["where"] == "node" and not nodes.screen_key(target["id"]):
            return termws.close(down, nodes.relay_unheard(target["name"]))
        node = target["where"] == "node"
        words = [v for k, v in urllib.parse.parse_qsl(urllib.parse.urlsplit(
            self._scoped_arg(args, node=node, nid=target["id"] if node else "")).query) if k == "arg"]
        who_raw = self._who_raw()

        def alive():
            if kept_out(who_raw):
                return "the controller is in maintenance mode"
            return (self._term_decide(args, opened=target)[2] or ("",))[0]
        here = None
        if vmm:
            here = vms.present(f"{vmm.group(1)}/{vmm.group(2)}", "console",
                               (self._who() or {}).get("name") or self._principal(),
                               users.uid_of(self._who() or {}) or "")
        try:
            if node:
                ro = self._term_ro(self._who(), _term_arg(args)) and not (_ARG_CTR.match(_term_arg(args)) or vmm)
                kind = "ctr" if (_ARG_CTR.match(_term_arg(args)) or vmm) else "ro" if ro else "rw"
                # A person's own terminal carries what opens their sealed
                # sign-ins there, wrapped to the agent; a container's
                # or a VM's never does, nor anybody else's.
                tk = None
                if kind != "ctr" and nodes.token_seal_on(target["id"]):
                    tk = tokenkeys.wrapped_for(target["id"], users.uid_of(self._who() or {}),
                                               ((nodes.node(target["id"]) or {}).get("reported") or {}).get("tokseal"))
                return termws.node(down, host=target["host"], port=target["screen"], key=nodes.screen_key(target["id"]),
                                   kind=kind, words=words, alive=alive, extra={"tk": tk} if tk else None,
                                   **nodes.relay_of(target["id"]), **dims)
            env = {k: v for k, v in os.environ.items() if k != "DASHBOARD_AUTH"}
            return termws.local(down, words, bbtty=str(HERE / "bb-tty"), env=env,
                                cwd=env.get("HOME") or "/", ro=self._term_ro(self._who(), _term_arg(args)),
                                alive=alive, **dims)
        finally:
            if here is not None:
                vms.gone(here)

    def _log_reader(self, arg):
        """(read, None) for a log this account may read, as a log tab
        follows it (termws.follow), or (None, why). Decided as the read it
        stands in for is: a job's as the Jobs page reads it, the
        controller's as Settings' Logs downloads it."""
        kind, _, rest = arg[len("log:"):].partition(":")
        if kind == "job":
            jid = rest
            if not re.fullmatch(r"j_[0-9a-f]{6,16}", jid):
                return None, "no such job"

            def read():
                mine, system = self._jobs_scope()
                body, status = nodes.jobs_view(jid, {}, mine, system, self._jobs_hidden())
                if status != 200 or not body.get("id"):
                    raise ValueError(body.get("error") or "no such job")
                log = body.get("log") or ""
                st = body.get("state") or ""
                done = st in ("succeeded", "failed", "canceled")
                return (log if isinstance(log, str) else "\n".join(log)), (f"the job {st}" if done else "")
            try:
                read()
            except ValueError as e:
                return None, str(e)
            return read, None
        if kind == "controller":
            if users.may(self._who(), "controller-read"):
                return None, "reading the controller's log is an administrator's"
            path = logs.log_dir() / logs.boot_name()

            def read():
                try:
                    data = path.read_bytes()[-512 * 1024:]
                except OSError:
                    data = b""
                return data.decode("utf-8", "replace"), ""
            return read, None
        if kind == "node":
            # A machine's own log, as a person with the debug
            # grant reads it from the node's row: the stream's last lines,
            # read again every ten seconds (each read is a job on the node,
            # so not every second), the screen drawn afresh when they move.
            nid, _, stream = rest.partition(":")
            who = self._who() or {}
            if who.get("session") or users.may(who, "debug"):
                return None, "a machine's logs are an account's with the debug grant"
            if not nodes.node(nid) or stream not in nodes.LOG_STREAMS:
                return None, "no such node or log"
            held = {"at": 0.0, "text": ""}

            def read():
                if time.time() - held["at"] >= 10:
                    held["at"] = time.time()
                    r = nodes.log_read_named(self._principal(), nid, stream, 400)
                    if r.get("error"):
                        raise ValueError(r["error"])
                    held["text"] = str(r.get("out") or "")
                return held["text"], ""
            return read, None
        if kind == "ci":
            # A CI run's jobs and their logs, as /api/ci-runs
            # reads one for an account that sees the project: fetched from
            # the git host once, since a finished run's log does not move,
            # and the project's visibility asked again as the tab is kept.
            name, _, run = rest.rpartition(":")
            if not name or not run.isdigit():
                return None, "a CI run's log is named by its space and its run"
            if name not in set(project_names(self._who())):
                return None, f"not a space: {name}"
            held = {}

            def read():
                if "text" not in held:
                    try:
                        held["text"] = _ci_log_text(cilogs.log(name, int(run)))
                    except cilogs.Refused as e:
                        held["text"] = f"{product.said} {e}\n"
                return held["text"], "the run's log as GitHub keeps it"
            return read, None
        if kind == "dm":
            return self._dm_log_reader(rest)
        if kind == "pod":
            # A pod's log in one of a space's environments:
            # log:pod:REPO:ENV:POD[:CONTAINER], read with the environment's
            # deployer, its end read again every five seconds, as Deploy
            # Read on the space allows, asked again with each read.
            bits = rest.split(":")
            if len(bits) not in (3, 4) or not all(bits):
                return None, "a pod's log is named by its repository, its environment and the pod"
            repo, env, pod, ctr = (bits + [""])[:4]
            held = {"at": 0.0, "text": ""}

            def read():
                why = users.may(self._who(), "deploy-read", repo)
                if why:
                    raise ValueError(why)
                if time.time() - held["at"] >= 5:
                    held["at"] = time.time()
                    r = kubeview.logs(repos.key_of(repo), env, pod, ctr, 400)
                    if r.get("error"):
                        raise ValueError(r["error"])
                    held["text"] = r["text"]
                return held["text"], ""
            try:
                read()
            except ValueError as e:
                return None, str(e)
            return read, None
        return None, f"no log of the kind {kind or 'named'} is read here"

    def _dm_log_reader(self, rest):
        """`log:dm:NODE:CONTAINER`: any one container's log in a dock tab,
        as the Containers page reads it (_docker_ctl's logs: docker-write,
        and the container's project on the account's list), running or not,
        on a node or on this controller; its last 400 lines read again every
        five seconds. Where a running container's node serves a terminal its
        log streams instead (log:ctr:, bb-tty)."""
        nid, _, name = rest.partition(":")
        me = self._who() or {}
        if me.get("session"):
            return None, "a container's log tab is a person's"
        if not devapp._CTR_NAME.match(name):
            return None, "no such container"
        nid, why = self._node_asked(nid)
        if why:
            return None, why
        with devapp.on_node(nid or None):
            owner = containers.owner_named(name)
        # Containers Read on the container's own space, as its area says.
        if why := self._ctr_may(me, "docker-read", owner, nid or "") or self._not_on_list(me, owner):
            return None, why
        held = {"at": 0.0, "text": ""}

        def read():
            if time.time() - held["at"] >= 5:
                held["at"] = time.time()
                body, status = containers.admin_verb("logs", name, nid, "")
                if status != 200 or body.get("error"):
                    raise ValueError(body.get("error") or "the log could not be read")
                held["text"] = str(body.get("text") or "")
            return held["text"], ""
        return read, None

    def _log_own(self, arg, args, dims):
        """/termws?arg=log:...: a log in a dock tab, followed
        as it is written and read-only, its reader asked again every few
        seconds and the tab ended when it may no longer read it. A
        container's is followed on its node (bb-tty's log:ctr:, docker logs
        as the docker account), carried signed as its shell is."""
        if _ARG_LOGCTR.match(arg):
            no = self._ctr_log_refused(arg, self._who())
            if not termws.upgrade(self):
                return self._json({"error": no or "a websocket is asked for here"}, 403 if no else 400)
            if no:
                return termws.close(self.connection, no)
            m = _ARG_LOGCTR.match(arg)
            target = ctr_target(m.group(1), m.group(2))
            # A container on this controller, or on a node whose agent
            # serves no terminal, is read here instead, as log:dm: is.
            if target["where"] != "node" or not target.get("term"):
                read, why = self._dm_log_reader(f"{target.get('id', '') if target['where'] == 'node' else ''}:{m.group(3)}")
                if why:
                    return termws.close(self.connection, why)
                who_raw = self._who_raw()
                return termws.term_follow(self.connection, read, lambda: "the controller is in maintenance mode" if kept_out(who_raw) else "")
            words = [v for k, v in urllib.parse.parse_qsl(urllib.parse.urlsplit(
                self._scoped_arg(args, node=True)).query) if k == "arg"]
            who_raw = self._who_raw()

            def alive():
                if kept_out(who_raw):
                    return "the controller is in maintenance mode"
                return self._ctr_log_refused(arg, self._who())
            if not nodes.screen_key(target["id"]):
                return termws.close(self.connection, nodes.relay_unheard(target["name"]))
            return termws.node(self.connection, host=target["host"], port=target["screen"], key=nodes.screen_key(target["id"]),
                               kind="ctr", words=words, alive=alive, **nodes.relay_of(target["id"]), **dims)
        read, why = self._log_reader(arg)
        if not termws.upgrade(self):
            return self._json({"error": why or "a websocket is asked for here"}, 403 if why else 400)
        if why:
            return termws.close(self.connection, why)
        who_raw = self._who_raw()

        def alive():
            if kept_out(who_raw):
                return "the controller is in maintenance mode"
            return self._log_reader(arg)[1] or ""
        return termws.term_follow(self.connection, read, alive)

    def _static(self, rel, ctype):
        """A file that IS the app (index.html and the tab scripts), served so
        a browser notices when the image changes.

        They went out with no validator and no cache directive at all, which
        leaves it to the browser's own heuristics: a phone could hold the old
        page across a container update and show yesterday's dashboard against
        today's server, with nothing on screen admitting it. `no-cache` is not
        "do not store", it is "ask me first", so the usual answer stays a 304
        of a few bytes and the new bytes arrive the moment the file changes.
        The tag is the file's own size and mtime, which is what changes when
        an image does, and costs one stat rather than a hash of 700KB.

        A script the page names with its version (?v=, _versioned_page) is
        another matter: that address is only ever this file as it is now, so
        a browser that has it need not ask at all. Asked for under its own
        version it is kept for good; under no version, or one the file has
        moved past, it is asked about as before. Eighty-one scripts were
        eighty-one questions on every load, each answered by reading and
        compressing the file before looking at what the browser held.
        """
        try:
            st = (HERE / rel).stat()
        except OSError:
            return self._json({"error": "not found"}, 404)
        version = f"{st.st_size:x}-{st.st_mtime_ns:x}"
        tag = f'W/"{version}"'
        page, own = rel == "index.html", rel == "terminal.html"
        asked = self._q().get("v", [""])[0]
        cache = "private, max-age=31536000, immutable" if not page and asked == version else "no-cache"
        raw = None
        if page:
            try:
                raw = leanpage.served(HERE / rel)
            except OSError:
                return self._json({"error": "not found"}, 404)
            raw, tag = _versioned_page(raw, tag)
        elif own:
            try:
                raw, tag = self._term_page((HERE / rel).read_bytes(), tag)
            except OSError:
                return self._json({"error": "not found"}, 404)
        if self.headers.get("If-None-Match") == tag:
            self.send_response(304)
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", cache)
            return self.end_headers()
        wants = "gzip" in self.headers.get("Accept-Encoding", "")
        kept = _static_kept.get((rel, wants))
        if kept and kept[0] == tag:
            _, body, zipped, policy = kept
        else:
            if raw is None:
                try:
                    raw = leanpage.served(HERE / rel) if _lean(rel) else (HERE / rel).read_bytes()
                except OSError:
                    return self._json({"error": "not found"}, 404)
            if page:
                raw = (raw.replace(b"<title>AerieOS</title>", b"<title>" + PRODUCT.encode() + b"</title>", 1)
                       .replace(b"<h1>AerieOS</h1>", b"<h1>" + PRODUCT.encode() + b"</h1>", 1))
            body, zipped = self._gzip(raw)
            # The page's policy: its own scripts and styles,
            # the inline blocks it ships by their hash.
            policy = csp.header(raw) if ctype.startswith("text/html") else ""
            # What was sent, kept while the file is as it was: one entry a
            # file and a way of sending it, replaced when the file moves.
            _static_kept[(rel, wants)] = (tag, body, zipped, policy)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        if policy:
            self.send_header("Content-Security-Policy", policy)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
        if zipped:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("ETag", tag)
        self.send_header("Cache-Control", cache)
        self.end_headers()
        return self.wfile.write(body)

    def _gzip(self, body):
        """The body, compressed when the client takes gzip and it pays.

        The page is ~150KB of inline everything and the status snapshot a
        phone polls every fifteen seconds is tens of KB of JSON, and both shrink
        by roughly four fifths. Below ~1400 bytes (one MTU) the header
        shuffle costs more than it saves, so small answers go as they are.
        """
        if (len(body) >= 1400
                and "gzip" in self.headers.get("Accept-Encoding", "")):
            return gzip.compress(body, 6), True
        return body, False

    def _json(self, obj, code=200, cookie=None):
        # Held while _post records what a write means for the sessions: it
        # sends the reply itself once that is done.
        if getattr(self, "_held", None) is not None:
            self._held.append((obj, code, cookie))
            return None
        body, zipped = self._gzip(json.dumps(obj).encode())
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        # A fresh session cookie, when the answer changed what the old one
        # was signed over, such as an account renaming itself.
        if cookie:
            self.send_header("Set-Cookie", f"bb_session={cookie}; Path=/; "
                             f"Max-Age={SESSION_DAYS * 86400}; HttpOnly; SameSite=Strict"
                             + ("; Secure" if self._over_tls() else ""))
        # A session token's renewal, when _who decided one was due: bb and
        # the hooks read this header and write the token where bb looks.
        fresh = getattr(self, "_renewed", "")
        if fresh:
            self.send_header("X-BB-Session", fresh)
            self._renewed = ""
        # no-store, declared rather than assumed: preloading /api/status made
        # it cache-eligible, and a reload that revived a stale layout snapshot
        # from the browser cache then overwrote the real one on the next save.
        # State answers are for right now, never for later.
        self.send_header("Cache-Control", "no-store")
        if zipped:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _safely(self, fn):
        """Turn a handler blowing up into a 500 the page can show.

        Without this the exception unwinds past handle_one_request and the
        connection just closes, which the browser reports as a network error,
        the one failure mode that looks identical to the container being gone.
        """
        t0 = time.monotonic()
        timing.start()
        try:
            try:
                return fn()
            finally:
                cpu, parts = timing.finish()
                trace_note(self, (time.monotonic() - t0) * 1000, cpu, parts)
        except (BrokenPipeError, ConnectionResetError):
            # The other end went away mid-answer: a download canceled, a tab
            # closed. Nothing failed here and nobody is left to answer, so it
            # is one quiet line, not a traceback that aerie diag lists as a fault.
            print(f"[dashboard] {self.command} {self.path.partition('?')[0]}: the client left "
                  "before the answer was sent", flush=True)
        except statefile.Unreadable as e:
            # A store that cannot be read was not written over: the person's
            # to mend, said in the writer's own sentence, and no fault of
            # the handler's to trace.
            print(f"[dashboard] {self.command} {self.path.partition('?')[0]}: {e}", flush=True)
            try:
                self._json({"error": str(e)}, 409)
            except OSError:
                pass                                    # client already left
        except Exception as e:                          # noqa: BLE001 (last resort)
            # Broad by definition: this is the one place a handler's bug is
            # turned into an answer. The log gets the traceback the answer
            # cannot carry.
            print(f"[dashboard] {self.command} {self.path.partition('?')[0]}: "
                  f"{type(e).__name__}: {e}\n{traceback.format_exc()}", flush=True)
            try:
                self._json({"error": f"{type(e).__name__}: {e}"}, 500)
            except OSError:
                pass                                    # client already left

    def _begin(self):
        """A request begins: what the last one on this connection proved and
        set is forgotten (a kept connection serves several, on
        one thread), and each state file is looked at once in this one
        (statefile.begin_request)."""
        self._who_memo = self._who_raw_memo = self._sent = None
        self._maint = self._basic_2fa = False
        self._renewed = ""
        self._held = None
        _writing.who = None
        gitcreds.ACTING.set("")
        statefile.begin_request()

    def _end(self):
        """A request ends: one that sent no reply through send_response (a
        websocket's, written by hand, or none) ends its connection too."""
        statefile.end_request()
        if self._sent is None:
            self.close_connection = True

    def do_GET(self):
        self._begin()
        try:
            if not self._tunnel_refused():
                self._safely(self._get)
        finally:
            self._end()

    def do_POST(self):
        self._begin()
        try:
            if not self._tunnel_refused():
                self._safely(self._post)
        finally:
            self._end()

    def _tunnel_refused(self):
        """A node's tunnel address asks for the agent's API or nothing
        (nodes.tunnel_refuses): by the socket's own address, and
        through a tunnel from home by the hostname the node was
        enrolled at, or an edge's own headers, which only narrow their writer.
        While the node store is down the nodes' own tunnel addresses and
        hostnames cannot be read, and what is known without it is refused
        all the same: the controller's own tunnel, by its edge's mark or
        the hostname the settings name."""
        host = self.headers.get("Host", "")
        own = settings.get("tunnel_host")
        peer = self.client_address[0] if self.client_address else ""
        path = self.path.partition("?")[0]
        # Cloudflare's own mark on what came through the controller's own
        # tunnel, whose cloudflared asks this machine's loopback: every
        # request Cloudflare proxies carries Cf-Ray, so a dashboard simply
        # put behind Cloudflare under its own name was refused everything
        # but the agents' API. Other tunnels are known by the hostname, and
        # the controller's own public hostname is one whatever rule the
        # tunnel carries, so a rule left wide reaches no page.
        edge = nodes.own_tunnel_edge("Cf-Ray" in self.headers, peer) \
            or bool(own and host.lower().rsplit(":", 1)[0] == own)
        if NODES_DOWN:
            why = ("this hostname is the controller's tunnel, which reaches the agent's API and nothing else"
                   if edge and not path.startswith("/api/v1/agent/") else "")
        else:
            why = nodes.tunnel_refuses(peer, path, host=host, edge=edge)
        if why:
            self._safely(lambda: self._json({"error": why}, 403))
        return bool(why)

    # The favicon set, generated by `aerie tool graphics favicon` from static/favicon.svg (the
    # header robot as a standalone file) and committed. An allow-list by full
    # path (the same shape as everything else the page can ask for), so this
    # never grows into a general file server by accident.
    FAVICONS = {
        "/favicon.ico": ("favicon.ico", "image/x-icon"),
        "/favicon.svg": ("favicon.svg", "image/svg+xml"),
        "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
    }

    def _get(self):
        path = self.path.split("?")[0]
        # Nobody owns this container yet: everything but the assets the card
        # itself needs is the first-run screen. Not a redirect from /login
        # alone: a bookmark, a phone reopening the app, and the WebUI link
        # all arrive at "/", and each of them should land on the thing that
        # has to happen rather than on a sign-in with nothing to sign in to.
        # The agents' API is not a page and carries its own token: a
        # controller installed bare metal enrolls its own machine as a node
        # before anybody has made the first account, and its agent's
        # download met the first-run card.
        if path.startswith("/api/v1/agent/"):
            return self._agent()
        if path.startswith("/api/v1/move/"):
            # The other controller's door: a proof under the move
            # key, never a credential of either side.
            return self._move_peer()
        # Started from the medium's Install entry: one page until the
        # machine restarts from its disk, and no account made meanwhile.
        if osinstall.asked() and path not in ("/favicon.ico", "/favicon.svg"):
            return self._install_page()
        # An accounts file that cannot be read is not a fresh install.
        if users.unreadable() and path not in ("/favicon.ico", "/favicon.svg"):
            return self._login_page(ACCOUNTS_UNREADABLE)
        # The two pages a fresh install's first page links to (landing a move,
        # restoring a saved configuration) are for exactly this moment, and
        # each refuses itself once an account exists: sent the first page in
        # their place, both of its links led back to it.
        if not users.all_users() and path not in ("/favicon.ico", "/favicon.svg", "/login/move", "/login/restore"):
            return self._login_page(setup=True)
        if path == "/login":
            return self._login_page()
        if path == "/login/move":
            return self._move_page() if not users.all_users() else self._login_page("This controller already has an account; a move lands only on a fresh install.")
        if path == "/login/restore":
            return self._restore_page() if not users.all_users() else self._login_page("This controller already has an account; a saved configuration lands only on a fresh install.")
        if path == "/login/setup" and self._authed():
            return self._setup_2fa_page()
        if path == "/logout":
            # Asked by a page of another site or origin, it signs nobody out:
            # any page could link a visitor here. Typed, bookmarked or
            # pressed on this dashboard's own page, it does.
            if self._sign_out_elsewhere():
                self.send_response(302)
                self.send_header("Location", "/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
            return self._logout()
        if path.startswith("/api/v1/device/"):
            return self._device()
        if path == "/api/v1/healthz":
            # Open, like the agent door: a monitor asks this without the
            # operator's credential, and it says alive-and-the-store-answers
            # with two counts, nothing that names a machine (docs/nodes.md §9).
            body, code = ((jobs.healthz() if not NODES_DOWN
                           else ({"ok": False, "error": NODES_DOWN}, 503)))
            return self._json(body, code)
        if not self._authed():
            return self._deny()
        if self._two_factor_gate(path):
            return None
        # The page is a person's: a session's token opens the
        # routes SESSION_ROUTES names, all of them under /api/, and none of
        # the page, its scripts, a terminal, a VM's screen, a companion
        # app's file or the metrics.
        if not path.startswith("/api/") and (self._who() or {}).get("session"):
            return self._json({"error": SESSION_NOT_THE_PAGE}, 403)
        if path == "/metrics":
            if NODES_DOWN:
                return self._json({"error": NODES_DOWN}, 503)
            # Every node's figures: the Nodes page's, Nodes Read
            # (anybody signed in read them).
            if self._refused("nodes-read"):
                return None
            body = jobs.metrics_text().encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return None
        # A VM's screen: noVNC's page and client, and the relay to the
        # VM's node.
        if path.startswith("/novnc/"):
            return self._novnc(path[len("/novnc/"):])
        # xterm.js and its fit addon, vendored beside the page.
        if path.startswith("/vendor/"):
            return self._vendor(path[len("/vendor/"):])
        if path == "/screen/ws":
            return self._screen_proxy()
        if path == "/termws":
            return self._term_own()
        # One terminal on a page of its own: a tab popped out of the dock,
        # and the Android app's session screen.
        if path == "/terminal":
            return self._static("terminal.html", "text/html; charset=utf-8")
        if path.startswith("/apps/"):
            return self._app_file(path)
        # The page's companion scripts: a new surface is a new classic-script
        # file beside index.html (docs/nodes.md §13), served by name from the
        # list the page's own script tags make (page_scripts), so it never
        # grows into a general file server by accident.
        if path.startswith("/") and path[1:] in page_scripts():
            return self._static(path[1:], "text/javascript; charset=utf-8")
        if path.startswith("/") and path[1:] in page_styles():
            return self._static(path[1:], "text/css; charset=utf-8")
        if self.path.split("?")[0] in ("/", "/index.html"):
            return self._static("index.html", "text/html; charset=utf-8")
        if fav := self.FAVICONS.get(self.path.split("?")[0]):
            name, ctype = fav
            try:
                body = (HERE / "static" / name).read_bytes()
            except OSError:              # a checkout that predates the assets
                return self._json({"error": "not found"}, 404)
            # The .ico is several sizes of uncompressed bitmap, a third of a
            # megabyte as it sits and a thirtieth of that compressed.
            zipped = False
            if name.endswith((".ico", ".svg")):
                body, zipped = self._gzip(body)
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            if zipped:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(body)))
            # A day: the icon changes when the image does, and a stale tab
            # icon for a day is invisible next to re-fetching it every poll.
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            return self.wfile.write(body)
        # A feature this install switched off answers its sentence.
        if self._feature_off("GET", path):
            return None
        # An exact route is the path without its query: /api/audit?n=50
        # and /api/router?node=N are the exact routes' own reads.
        if path.startswith("/api/") and (why := self._get_cross_site()):
            return self._json({"error": why}, 403)
        for how, route, name in GET_ROUTES:
            if (path == route) if how == "exact" else path.startswith(route):
                if (why := self._work_refused(route, (self._q()
                                                     .get("project") or [""])[0])):
                    return self._json({"error": why}, 400)
                if (why := route_gate(name, self._who())):
                    return self._json({"error": why}, 403)
                if (old := self._client_too_old(route)):
                    return self._json(old, 426)
                return getattr(self, name)()
        self._json({"error": "not found"}, 404)

    def _client_too_old(self, route=""):
        """The answer for a client from before this controller's window, or
        None: a session's command by the number it says (session_api_refused;
        asked of a session's token alone, a browser says no such number), the
        phone app by the one in its User-Agent (app_api_refused), on every
        route but the one that tells it where the newer app is."""
        if (self._who() or {}).get("session"):
            why = session_api_refused(self.headers.get("X-Session-Api"))
            return {"error": why, "session_api": SESSION_API_MIN} if why else None
        why = app_api_refused(self.headers.get("User-Agent")) if route != "/api/meta" else ""
        return {"error": why, "api": APP_API, "api_min": APP_API_MIN} if why else None

    def _work_refused(self, route, project):
        """Why a route that reads or writes a repository's notebook or tree
        is refused for a project with no repository: it has no git
        and no notebook, and a read of its folder as one would make one.
        "" for every other route and project."""
        if route not in WORK_REFUSED or not project or not repos.is_work(project):
            return ""
        if route == "/api/rules" and self.command == "GET":
            return ""
        return (f"{registry.label(project)} has no repository, so it has no notebook (roadmap, bugs, rules of its "
                "own, wiki, design, memories) and no git; a session there builds containers and VMs. Add a "
                "repository to it for those.")

    def _get_trace(self):
        """GET /api/trace?since=T: what this server was asked since T,
        grouped by endpoint. For an admin or a session: the
        page's own behavior is what it describes, and a session diagnosing
        a tab that asks too much is the reader it exists for. Paths and
        query KEYS only, never values: a project's name in a query is the
        one thing here that is somebody's."""
        who = self._who()
        # Never a session's: the trace is every request the controller
        # answered, every project's paths among them.
        if not who or who.get("session") or not users.is_admin(who):
            return self._json({"error": DIAG_ELSEWHERE if (who or {}).get("session")
                               else "the trace is for an administrator"}, 403)
        q = self._q()
        try:
            since = float((q.get("since") or ["0"])[0])
        except ValueError:
            since = 0.0
        return self._json(trace_since(since))

    def _get_revs(self):
        """GET /api/revs."""
        # Deliberately tiny and deliberately cheap: this is polled every
        # second or two, where /api/status is polled every fifteen because
        # it runs git for every project. `p` is the projects the page has
        # notebooks open on, so the per-project half is one project's work
        # rather than the whole share's.
        # Absent and empty are different answers: a page with no notebook
        # open sends `p=` and wants none of the per-project tokens, where
        # `aerie` and the tests send no `p` at all and want them all.
        # keep_blank_values, or `p=` parses to nothing at all and reads
        # as the absent case, which is the opposite answer.
        q = urllib.parse.parse_qs(self.path.partition("?")[2],
                                  keep_blank_values=True)
        raw = q.get("p")
        ps = None if raw is None else [x for x in (raw[0] or "").split(",") if x]
        return self._json(revisions(self._who(), ps))

    def _get_status(self):
        """GET /api/status."""
        return self._json(snapshot(self._who()))

    def _get_live(self):
        """GET /api/live: who has a Claude session on each project this
        account sees, which of them are working and which asking, the maps
        the status payload also carries (projsessions.maps), alone and
        cheap. Fetched when the revs token `live` moves."""
        who = self._who()
        # ...each project on its list as its repositories, which the
        # sessions are named for.
        seen = None if users.sees_all(who) else [r for p in (who or {}).get("projects") or []
                                                  for r in (repos.members(p) or [p])]
        return self._json(projsessions.maps(tmux_sessions() + node_tmux_sessions(), seen))

    def _get_findings(self):
        """GET /api/findings: findings.view, scoped to the projects this
        account sees."""
        me = self._who() or {}
        return self._json(findings.view(project_list(me)))

    def _get_git(self):
        """GET /api/git: the notebook's Git view (gitview.view), for a
        project this account may see."""
        q = self._q()
        if not (name := self._project_asked(query=q)):
            return
        try:
            n = int(q.get("n", ["0"])[0])
        except ValueError:
            n = 0
        # The space's git: token as it is before the read: the view holds it
        # and reads again only for a token past it (the token first appearing
        # on the page read the whole view a second time, every time it opened).
        rev = _git_rev(name)
        body = gitview.view(name, q.get("what", [""])[0], sha=q.get("sha", [""])[0],
                            path=q.get("path", [""])[0], n=n,
                            branch=q.get("branch", [""])[0])
        if isinstance(body, dict) and not body.get("error") and q.get("what", [""])[0] in ("", "all", "status"):
            # Whose token a press would use, by name.
            body["token"] = _token_said(name, users.uid_of(self._who()))
            body["rev"] = rev
            # The whole view is the slow one (git over the tree, on a share
            # seconds): left as this account's last answer, for a page that
            # has read nothing yet (lastread).
            if not (q.get("sha", [""])[0] or q.get("path", [""])[0] or q.get("branch", [""])[0]):
                lastread.keep(users.uid_of(self._who()), urllib.parse.unquote(self.path), body)
        elif (isinstance(body, dict) and not body.get("error") and q.get("what", [""])[0] == "diff"
              and q.get("path", [""])[0] and not q.get("sha", [""])[0]):
            # ...and each changed file's diff, which the view opens with and
            # which is one more git over the tree apiece.
            lastread.keep(users.uid_of(self._who()), urllib.parse.unquote(self.path), body)
        return self._result(body)

    def _get_last(self):
        """GET /api/last?path=ADDRESS: what this account was last answered at
        that address by one of the reads that take seconds (lastread.take:
        {at, j}), or {} with nothing kept. The page asks it beside the read
        itself and draws whichever lands first; a session is kept nothing."""
        q = self._q()
        return self._json(*lastread.take(users.uid_of(self._who() or {}), q.get("path", [""])[0][:600]))

    def _get_forge_access(self):
        """GET /api/forge-access: what an agent may do on this project's git
        host, each ability with what its token says and the project's
        own override, from the kept measure; for a project this account
        sees."""
        if not (name := self._project_asked()):
            return
        return self._result(forgeaccess.view(name))

    def _get_changelog(self):
        """GET /api/changelog: changelog.reading, for a project this account
        sees."""
        q = self._q()
        if not (name := self._project_asked(query=q)):
            return
        comp = q.get("component", [""])[0]
        out, code = changelog.reading(name, comp)
        if code == 200 and isinstance(out, dict) and out.get("text") is not None:
            out = out | _changelog_bugs(name, comp, out.get("groups"))
        return self._json(out, code)

    def _get_tls(self):
        """GET /api/tls: what the dashboard is served over (tls.status), for
        an account that reads the controller; with download=1 the
        certificate itself, for a phone to pin."""
        if self._refused("controller-read"):
            return
        q = self._q()
        if q.get("download", [""])[0]:
            pem = tls.certificate_pem().encode()
            if not pem:
                return self._json({"error": "no certificate is in force: the dashboard is served over http"}, 404)
            self.send_response(200)
            self.send_header("Content-Type", "application/x-pem-file")
            self.send_header("Content-Disposition", 'attachment; filename="controller-certificate.pem"')
            self.send_header("Content-Length", str(len(pem)))
            self.end_headers()
            self.wfile.write(pem)
            return None
        return self._json(tls.status(settings.get))

    def _csp_report(self):
        """POST /api/csp-report: what a browser refused under the page's
        policy, kept for the Doctor (csp.report). The browser
        sends it on its own, from the login page too, so it is taken before
        the credential check, from anyone, and kept small."""
        n = self._content_length()
        if not 0 <= n <= 8192:
            return self._json({"error": "body too large"}, 413)
        body = self._read_body(n)
        if body is None:
            return None
        who = self._who() or {}
        csp.report(body, who.get("name") or "")
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _tls(self, req):
        """POST /api/tls {action: issue}: a Let's Encrypt certificate for the
        Connection section's hostname asked for now, by DNS-01 through the
        Cloudflare API token (nginxproxy's hooks), for an account that
        changes the controller's settings."""
        if self._refused("controller"):
            return
        if field(req, "action") != "issue":
            return self._json({"error": "unknown action"}, 400)
        return self._json(_tls_issue())

    def _get_audit(self):
        """GET /api/audit: who did what to this install (db.audit_page) for
        the Audit page, newest first, a page at a time
        (before=TIME), by one person (person=NAME) or one machine
        (machine=NODE_ID); with the people and the machines to pick from.
        For an account that reads the controller's area: Controller Read, as
        it says and as the page is drawn (it asked for Write)."""
        if self._refused("controller-read"):
            return
        q = self._q()
        person, machine = q.get("person", [""])[0][:120], q.get("machine", [""])[0][:40]
        try:
            before, n = int(q.get("before", ["0"])[0]), min(500, max(1, int(q.get("n", ["100"])[0])))
        except ValueError:
            before, n = 0, 100
        names = {n_["id"]: n_.get("name") or n_["id"] for n_ in nodes.node_list(all=True)}
        rows, total = db.audit_page(n, before, f"user:{person}" if person else "", machine)
        out = [{"at": r["at"], "who": r["principal"][5:] if str(r["principal"]).startswith("user:") else r["principal"],
                "action": r["action"], "target": r["target"], "machine": names.get(r["target"], ""),
                "params": r["params"]} for r in rows]
        return self._json({"rows": out, "total": total,
                           "people": sorted(u["name"] for u in users.all_users()),
                           "machines": [{"id": k, "name": v} for k, v in sorted(names.items(), key=lambda kv: kv[1])]})

    def _get_version(self):
        """GET /api/version."""
        if not (name := self._project_asked()):
            return
        # What would keep a release's APK from being signed,
        # said by Release's confirm before the tag is made.
        rs = releasesign.readiness(name)
        # The tokens the view watches, as they are before the read (see _get_git).
        at = {"rev_git": _git_rev(name), "rev_ver": _ver_rev(name)}
        return self._json(lastread.keep(users.uid_of(self._who() or {}), urllib.parse.unquote(self.path),
                                        version_payload(name) | {"release_sign": rs["why"] if rs["wanted"] else ""} | at))

    def _get_artifacts(self):
        """GET /api/artifacts: artifacts.tab_view, for a project this account
        sees."""
        if not (name := self._project_asked()):
            return
        return self._json(artifacts.tab_view(name, users.uid_of(self._who())))

    def _get_artifact(self):
        """GET /api/artifact: one file of a project's, as a download
        (artifacts.download)."""
        q = self._q()
        if not (name := self._project_asked(query=q)):
            return
        got, status = artifacts.download(name, q.get("path", [""])[0], q.get("tree", [""])[0])
        if status != 200:
            return self._json(got, status)
        return self._attachment(*got, "application/octet-stream")

    def _get_apps(self):
        """GET /api/apps: the apps this controller offers and holds
        (apps.view), for the Library's companion cards and the Settings section."""
        return self._json(apps.view())

    def _apps(self, req):
        """POST /api/apps: look at the release again now (apps.check_now).
        An administrator's, as the switches beside it are."""
        if self._refused("controller"):
            return None
        if field(req, "action") != "check":
            return self._json({"error": "the one action is check"}, 400)
        return self._json({"ok": True, "started": apps.check_now(), **apps.view()})

    def _pc(self, req):
        """POST /api/pc: a PC is not lent to a space. The aerie command of a
        release that lent one still asks: lent answers that none is, and a
        verb is refused in words."""
        if not (self._who() or {}).get("session"):
            return self._json({"error": "aerie pc is a session's"}, 403)
        if field(req, "action") == "lent":
            return self._json({"pcs": [], "mode": "deny", "verbs": []})
        return self._json({"error": "lending a PC to a space is not part of this release"}, 400)

    def _app_file(self, path):
        """GET /apps/NAME/FILE: an app this controller holds, as a download,
        for anybody signed in (apps.path names only what the index holds)."""
        name, _, fname = path[len("/apps/"):].partition("/")
        p = apps.path(name, fname)
        if not p:
            return self._json({"error": f"this controller holds no {fname or name}"}, 404)
        return self._send_file({"path": p, "ctype": "application/octet-stream",
                                "headers": {"Content-Disposition": f'attachment; filename="{p.name}"'}})

    def _get_meta(self):
        """GET /api/meta."""
        # What the companion app asks first: the surface number this
        # dashboard serves, the image it is, and where a newer app is: the
        # one this controller fetched from its release, else
        # the newest in AerieOS's own dist/ as before.
        held = next((a["files"][0] for a in apps.view()["apps"] if a["name"] == "android" and a["files"]), None)
        apk = {"apk": held["file"], "apk_sha256": held["sha256"], "apk_url": held["url"]} if held else \
            {"apk": app_apk(), "apk_sha256": app_apk_sha(), "apk_url": ""}
        # ...and, for a session that names its node, the agent there and when
        # it was built: what aerie status says beside the controller's.
        agent = {}
        nid = self._q().get("node", [""])[0]
        if nid and (self._who() or {}).get("session") and not NODES_DOWN:
            ag = (nodes.node(nid) or {}).get("agent") or {}
            agent = {"version": str(ag.get("version") or ""), "built": str(ag.get("built") or "")}
        return self._json({"api": APP_API, "api_min": APP_API_MIN, "version": image_stamp().get("version") or "",
                           "image": image_stamp().get("rev") or "",
                           "built": image_stamp().get("built") or "", **apk,
                           **({"agent": agent} if agent else {})})

    def _get_welcome(self):
        """GET /api/welcome: AerieOS's own changelog for the welcome panel
        (changelog.welcome), and where this account last looked."""
        return self._json(changelog.welcome(str(users.prefs(self._who()).get("image_seen") or "")))

    def _get_source(self):
        """GET /api/source: the code base as a zip, from the Artifacts view
        (artifacts.source_download). A person's download: a session's token
        does not reach this route (SESSION_ROUTES), and a session has the
        tree already."""
        if not (name := self._project_asked()):
            return
        got, status = artifacts.source_download(name)
        if status != 200:
            return self._json(got, status)
        return self._attachment(*got, "application/zip")

    def _attachment(self, fname, data, ctype):
        """Bytes as a download named `fname`, which the caller has made safe
        for the header."""
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        return None

    def _get_logs_download(self):
        """GET /logs/download: the container's own log, every project's
        traffic in it, or the diagnostics whole (logs.download): Controller
        settings' to read, the diagnostics with them, since they hold the bug
        reports a person reads there."""
        if self._refused("controller-read"):
            return None
        q = self._q()
        got, status = logs.download((q.get("what") or [""])[0], self._principal())
        if status != 200:
            return self._json(got, status)
        return self._attachment(*got)

    def _get_phone(self):
        """GET /api/phone."""
        # Not on the status poll: a probe is a job on a node, so the tab
        # asks when it is opened or pressed, and reads the cache between.
        q = self._q()
        # A probe is a job on the named node, and a session's token is
        # bound to one project's node and no other (the same rule the
        # jobs endpoint keeps): a session reads the cache, an account
        # may ask the node.
        return self._json(self._phone_payload(node=(q.get("node") or [""])[0],
                                              probe=bool(q.get("probe")) and not (self._who() or {}).get("session")))

    def _get_phone_wait(self):
        """GET /api/phone/wait?since=T: the companion app's live connection.
        Answers {token} at once when this account's phone asks,
        lease or grants differ from T, else holds the request until they
        do or about 45 s pass, so an ask reaches the app in a second rather
        than on Android's alarm. A person's, not a session's."""
        who = self._who() or {}
        q = self._q()
        since = q.get("since", [""])[0]
        uid, admin = users.uid_of(who), users.is_admin(who)
        end = time.time() + PHONE_WAIT_S
        while True:
            tok = phone.wait_token(uid, admin)
            if tok != since or time.time() >= end:
                return self._json({"token": tok})
            time.sleep(0.5)

    def _get_toolchains(self):
        """GET /api/toolchains."""
        # ?node= asks about another node's toolchain store: what its
        # census says it has, and the toolchain job in flight there. The
        # catalog is the same; the state is the node's (docs/nodes.md §6).
        # Without Toolchains Read the tab is not offered, and
        # this answers only for the nodes of the person's own projects,
        # which _node_asked keeps it to: what their projects build with.
        q = self._q()
        nid, why = self._node_asked(q.get("node", [""])[0])
        if why:
            return self._json({"error": why, "toolchains": []})
        if nid and nid != "local" and not NODES_DOWN:
            return self._json({**toolchains.payload_for_node(nid), "skills_shipped": skillsshipped.said()})
        return self._json({**toolchains.payload(), "skills_shipped": skillsshipped.said()})

    def _get_agents(self):
        """GET /api/agents?node=ID: the coding agents on one node (the
        Library's): each agent's row, the version against the latest and
        any job of its own, and the asking account's own plugins and MCP
        servers there. Answered for the nodes this account may look at."""
        q = self._q()
        nid, why = self._node_asked(q.get("node", [""])[0])
        if why or not nid or nid == "local":
            return self._json({"error": why or "which node?", "rows": []})
        n = nodes.node(nid) if not NODES_DOWN else None
        if not n:
            return self._json({"error": "no such node", "rows": []}, 404)
        out = {"node": nid, "name": n.get("name") or nid, "live": bool(n.get("live")), "rows": nodeagents.rows(n)}
        me = self._who() or {}
        if users.uid_of(me):
            mine = next((x for x in plugins.of(users.uid_of(me)) if x["node"] == nid), {})
            out["yours"] = {"plugins": mine.get("plugins") or [], "mcp": mine.get("mcp") or {}}
        return self._json(out)

    def _agents(self, req):
        """POST /api/agents: install (or update), remove or check one coding
        agent on one node (nodeagents.verb: the toolchain job its pack is installed by):
        whoever may install toolchains there."""
        if self._refused_on_node("toolchains-write", field(req, "node")):
            return
        if req.get("action") in ("install", "update") and (why := nodes.builds_elsewhere(field(req, "node"))):
            return self._json({"error": why}, 409)
        return self._json(*nodeagents.verb(self._principal(), req))

    def _get_emulator(self):
        """GET /api/emulator?node=ID: that node's system images, what could be
        added, and the image job there. The same node scope as Toolchains."""
        if NODES_DOWN:
            return self._nodes_down()
        q = self._q()
        nid, why = self._node_asked(q.get("node", [""])[0])
        if why or not nid:
            return self._json({"error": why or "no node named"})
        got = emulator.payload(nid)
        # ...and each project's phones there, of the projects this account
        # sees: the Emulator page is where a phone is removed.
        if not got.get("error"):
            who = self._who()
            st = ((nodes.node(nid) or {}).get("reported") or {}).get("storage") or {}
            got["phones"] = [p for p in st.get("phones") or []
                             if users.is_admin(who) or users.may_see(who, p.get("project") or "")]
        return self._json(got)

    def _get_users(self):
        """GET /api/users."""
        # The listing never carries a hash; all_users drops it. Projects
        # come from the same filtered list everything else reads, so an
        # admin cannot hand out what they cannot see themselves. Accounts
        # and roles Read lets one see it.
        if (why := self._area_read_why("accounts")):
            return self._json({"error": why}, 403)
        with timing.timed("users:tab_view"):
            got = users.tab_view(self._who(), project_names(self._who()),
                                 claudegrant.logins_of)
        # Each account's devices, for an administrator to see and cut off;
        # seeing and revoking only, never driving one.
        if users.is_admin(self._who() or {}):
            accts = users.load().get("users") or {}
            for u in got.get("users") or []:
                u["devices"] = devices.listed({"name": u.get("name"), **(accts.get(u.get("name")) or {})})
        return self._json(got)

    def _get_roles(self):
        """GET /api/roles: the Roles page: the areas, every role, and
        each account with its Global roles, the roles it holds on each
        project and the projects it is on. An administrator's whole; a
        project's owner sees the people and roles of the projects they own,
        to give those (users.assignable)."""
        me = self._who() or {}
        can = users.assignable(me)
        # Accounts and roles Read with nothing to give sees the whole of it,
        # to read: the page draws it without a control.
        readonly = not can["admin"] and not can["projects"] and not self._area_read_why("accounts", me=me)
        if not can["admin"] and not can["projects"] and not readonly:
            return self._json({"error": "the Roles page is an administrator's, a space owner's "
                                        "for their own spaces, or for reading, Accounts and roles Read's"}, 403)
        # By project: an entry kept under a repository's name counts
        # for the project it is in, as everywhere roles are read.
        scope = None if can["admin"] or readonly else {repos.key_of(p) for p in can["projects"]}
        people = []
        for u in users.all_users():
            full = users.get(u["name"]) or {}
            pr = {}
            for p, r in (full.get("project_roles") if isinstance(full.get("project_roles"), dict) else {}).items():
                k = repos.key_of(p)
                pr[k] = list(dict.fromkeys([*pr.get(k, []), *(r if isinstance(r, list) else [])]))
            on = list(dict.fromkeys(p if p == "*" else repos.key_of(p) for p in full.get("projects") or []))
            if scope is not None:
                pr = {p: r for p, r in pr.items() if p in scope}
                on = [p for p in on if p in scope]
            people.append({"name": u["name"], "uid": u["uid"], "role": u["role"],
                           "roles": [r for r in roles.roles_of(full) if r not in ("user",)]
                           if can["admin"] or readonly else [],
                           "project_roles": pr, "projects": on})
        all_projects = sorted((k for k in registry.repos_keys() if users.may_see(me, k)) if scope is None else scope,
                              key=lambda k: registry.label(k).lower())
        rs = roles.all_roles()
        if scope is not None:
            rs = {n: r for n, r in rs.items() if r.get("scope") == "projects"}
        # A project's owner role is named after its directory; the tab says
        # whose it is by the name the project is shown under.
        owners_of = {roles.owner_role_name(d): d for d in registry.labels()}
        # One whose project is not live (in the trash) is not listed: it is
        # kept for Put back, and listed it was counted as a project's owner
        # and could share a label with the live one shown under that name.
        # A role of the same cut name a live project holds wins.
        # ...and named by the project it is for, which is what the
        # page's projects are: a live repository's project's key.
        live_owned = set()
        for d in registry.live_dirs():
            owners_of[roles.owner_role_name(d)] = repos.key_of(d)
            live_owned.add(roles.owner_role_name(d))
        # ...and a project's own: its owner role is named for the
        # project as it is shown, which a repository's name need not match,
        # and unmatched it was offered under every project.
        for k in registry.repos_keys():
            owners_of[roles.owner_role_name(k)] = k
            live_owned.add(roles.owner_role_name(k))
        # ...and one named before either of those (a repository's old name,
        # a project's earlier key) by the project its note says it owns: tied
        # to that project while it is live, and left off the lists once it is
        # gone, where unmatched it was offered under every project.
        dirs, keys, gone = set(registry.live_dirs()), set(registry.repos_keys()), set()
        for n, r in rs.items():
            note = str(r.get("note") or "")
            if n in owners_of or not n.endswith("_owner") or not note.startswith("the owner of "):
                continue
            x = note[len("the owner of "):]
            k = repos.key_of(x) if x in dirs else x if x in keys else ""
            if k:
                owners_of[n] = k
                live_owned.add(n)
            else:
                gone.add(n)
        rs = {n: r for n, r in rs.items() if n not in gone and (n not in owners_of or n in live_owned)}
        # ...and which project it is for, so the People section offers it
        # under that project alone.
        rs = {n: (dict(r, label=f"Owner of {registry.label(owners_of[n])}", project=owners_of[n]) if n in owners_of else r)
              for n, r in rs.items()}
        return self._json({"roles": rs, "areas": [list(a) for a in roles.AREAS], "people": people,
                           "projects": all_projects, "admin": can["admin"], "readonly": readonly,
                           "me": me.get("name") or "",
                           # The roles this viewer may not give, with what each
                           # holds past theirs: its box is dead with that on
                           # its row, where it was live and the Save refused.
                           "nogive": users.not_to_give(None if readonly else me, rs, all_projects),
                           "owner": users.owner_name() or "", "node_areas": sorted(roles.NODE_AREAS),
                           # What an area's row opens on: the nodes for
                           # a node area, each runner (NODE_ID/SLOT) for the
                           # CI runner's.
                           "instance_areas": sorted(roles.INSTANCE_AREAS),
                           "nodes": [] if NODES_DOWN or not can["admin"] else
                           [{"id": n["id"], "name": n["name"]} for n in nodes.node_list()
                            if n.get("kind") != "local" and n.get("state") != "retired"],
                           # ...and each cluster for Clusters.
                           "clusters": [] if not can["admin"] else
                           [{"id": c["id"], "name": c["name"]} for c in clusters.listing()["clusters"]],
                           "runners": [] if NODES_DOWN or not can["admin"] else
                           # Named by what it serves: its registered name is
                           # its node's, which the line already says.
                           [{"id": f"{r['id']}/{r['slot']}", "node": r["node"],
                             "name": re.sub(r"^https?://", "", r.get("url") or "") or r["slot"]}
                            for r in runners.listing()]})

    def _get_nodes(self):
        """GET /api/v1/nodes: the Nodes page's read (nodes.tab_view), scoped to
        this account."""
        # The versioned surface starts here (docs/nodes.md §3): new
        # endpoints land under /api/v1 with their shapes written down;
        # the unversioned paths above migrate later, never both at once.
        if NODES_DOWN:
            return self._nodes_down()
        # Without Nodes Read the tab is not offered, and this
        # answers with the nodes of the person's own projects alone, which a
        # Claude sign-in on them needs, as below.
        # Scoped for an account that may not change a node: it sees the
        # ones its own projects build on and no others, because the list
        # is otherwise a way to learn what machines exist and what they
        # are called (roadmap #27). An administrator sees the registry.
        admin = users.may(self._who(), "admin") == ""
        v = nodes.tab_view(self._nodes_for(nodes.node_list()), admin)
        if admin:
            # After a move landed here: the nodes the bundle
            # named that have not said hello since, each with its line.
            v["move"] = {"arrived": move.restored(), "not_here": move.not_yet_here()}
        return self._json(v)

    def _get_old_compose(self):
        """GET /api/old-compose: the old system's containers as compose
        files in a zip, one each, to import from New container
        (adoptapps.export_zip). An administrator's, in a browser: their
        environments hold passwords."""
        me = self._who()
        if users.may(me, "admin"):
            return self._json({"error": "an administrator downloads these, in a browser"}, 403)
        own = nodes.node(_own_node_id() or "") if BARE_METAL and not NODES_DOWN else None
        if not own:
            return self._json({"error": "the old system's containers are read on the controller's own machine (a bare-metal install)"}, 404)
        got = adoptapps.export_zip(firstboot.kept_config(), (own.get("reported") or {}).get("adopted") or {})
        if not got:
            return self._json({"error": "nothing is read yet: Read what ran, on the Containers page"}, 404)
        db.audit(self._principal(), "old-compose", own["id"], {})
        return self._attachment(*got, "application/zip")

    def _get_home(self):
        """GET /api/home: home.read, the overview's numbers.
        The jobs are the ones this account sees on the Jobs page, scoped the
        same way; the machines and their containers only for an account
        that reads the Nodes area."""
        me = self._who()
        rows, names = [], {}
        if not NODES_DOWN:
            mine = None if users.may(me, "admin") == "" \
                else set(project_names(me))
            if mine is not None and self._area_read_why("jobs"):
                mine = {p for p in mine if roles.level_of(me, "projects", p, users.may_work)}
            with timing.timed("home:jobs"):
                got, _ = nodes.jobs_view("", {"n": ["500"]}, mine, hidden=self._jobs_hidden())
            rows, names = got.get("jobs") or [], got.get("nodes") or {}
        machines = not NODES_DOWN and not self._area_read_why("nodes")
        light = self._q().get("light", [""])[0] == "1"
        with timing.timed("home:read"):
            got = home.read(rows, names, machines, light)
        # Clusters ready of those kept, once one is, for an
        # account whose roles read the Kubernetes page: ready is every node
        # ready at its last read, which the Kubernetes page's Test asks again.
        if got[1] == 200 and not users.may(self._who(), "clusters-read"):
            kept = [c for c in clusters.listing()["clusters"]
                    if not users.may_instance(self._who(), "clusters-read", c["id"])]
            if kept:
                ok = [c for c in kept if not (c.get("facts") or {}).get("error")
                      and (c.get("facts") or {}).get("nodes") and c["facts"].get("ready") == c["facts"].get("nodes")]
                got = ({**got[0], "clusters": {"ready": len(ok), "all": len(kept)}}, 200)
        return self._json(*got)

    def _get_jobs(self):
        """GET /api/v1/jobs: nodes.jobs_view, narrowed to the projects this
        account may see unless it administers. A list's rows carry each
        job's spec cut to what names it; ?id= answers one job whole."""
        if NODES_DOWN:
            return self._nodes_down()
        q = self._q()
        mine, system = self._jobs_scope()
        body, code = nodes.jobs_view(q.get("id", [""])[0], q, mine, system, self._jobs_hidden())
        # Whether each live job's Cancel is this reader's, so the page draws
        # it only where the press would be taken.
        me = self._who()
        for j in body.get("jobs") or []:
            if j.get("state") not in ("succeeded", "failed", "canceled"):
                j["may_cancel"] = not self._job_cancel_why(me, j, mine)
        return self._json(body, code)

    def _jobs_scope(self):
        """(the projects whose jobs this account reads, None for all; the
        redaction its read of the node's own jobs goes through, or None):
        what the Jobs page and a job's log in the dock both
        read by."""
        me = self._who()
        # Every job for an administrator or for Jobs Read held on every node
        # (it was Accounts Write's, which is not about jobs).
        mine = None if users.is_admin(me or {}) or (not (me or {}).get("session")
                                                     and roles.level_of(me or {}, "jobs")
                                                     and roles.nodes_for(me or {}, "jobs") is None) \
            else set(project_names(me))
        # Without Jobs Read a person sees their projects' jobs alone, those
        # they may read; the Jobs tab is hidden for them.
        if mine is not None and not (me or {}).get("session") and self._area_read_why("jobs"):
            mine = {p for p in mine if roles.level_of(me, "projects", p, users.may_work)}
        # The node's own jobs (a toolchain install, an update) for whoever may
        # read the controller's diagnostics, which list them: a job named
        # there that could not be opened was a dead end.
        # Through diag's redaction, as the diagnostics themselves are.
        system = diag.redact if mine is not None and not self._diag_why() else None
        return mine, system

    def _jobs_hidden(self):
        """What of the jobs this reader does not see at all: a schedule's runs
        to a session (sessions neither see nor touch
        the schedules), whose scripts and logs are an administrator's."""
        if not (self._who() or {}).get("session"):
            return None
        return lambda j: str(j.get("requested_by") or "").startswith("schedule:")

    def _get_docker(self):
        """GET /api/docker: the manager's whole page, containers.manager_view,
        for the node this account may read; with a space and one of the
        nodes its containers may be on, that node as the space's, naming
        every such node."""
        # No node named means the default, which is the arrangement that
        # predates the picker.
        q = self._q()
        me = self._who() or {}
        sess = me.get("session") or ""
        # A session reads its own project's node, which is where it works,
        # whatever it asks for. Anybody else naming a project and no node
        # reads that project's (aerie devapp list outside a session).
        asked = q.get("node", [""])[0]
        proj = q.get("project", [""])[0]
        # A person naming a space and one of the nodes its containers may be
        # on reads that node as the space's (the notebook's Docker view, a
        # node at a time, since a row's presses go to the node its read
        # names): allowed by the space being theirs to see, as the read of
        # all of them below is, and answered with every such node so the
        # view knows which else to ask.
        places = None
        if proj and asked and not sess and proj in set(project_names(me)) and asked in devapp.container_nodes(proj):
            places = devapp.container_nodes(proj)
        if places is not None:
            where = None
            nid, why = asked, None
        elif sess or (not asked and proj):
            # A named project reads its own node's daemon, allowed by the
            # project being the account's to see rather than by the node
            # scope; the filter below still keeps the answer to the
            # account's projects. A project with no node has no daemon and
            # no containers anywhere: there is no primary docker manager for
            # it to fall to, so that is said.
            if not sess and self._not_project(proj):
                return None
            # A session reads its own project's containers, and those of a
            # project it reads (bb -p NAME devapp): reading them
            # is what reads means. Acting on them stays its own project's.
            name = proj if sess and proj and proj != sess and self._reads(proj) else sess or proj
            # Every node its containers may be on, its own first.
            where = devapp.container_nodes(name)
            nid, why = (where[0] if where else ""), None
            if not nid:
                return self._json({"error": f"{name} has no node, so it has no containers anywhere. "
                                            + no_node_advice(name),
                                   "blind": True, "instances": [], "containers": []})
        else:
            where = None
            nid, why = self._node_asked(asked)
        if why:
            return self._json({"error": why, "blind": True,
                               "instances": [], "containers": []})
        # What an account that is not an administrator sees is what belongs
        # to its projects, a session's to its own one.
        # Every space's at once is Containers Read held Everywhere
        # (containers-read); anything less sees the spaces it reads the
        # Containers of (Nodes Read on
        # every node was taken for every space's containers).
        seen = None
        if sess:
            seen = {name}
        elif not users.is_admin(me) and users.may(me, "containers-read"):
            seen = {p for p in project_names(me) if roles.level_of(me, "containers", p, users.may_work)}
        # /api/docker/stats: what the containers are using now, asked
        # beside the list once it has landed, so the list never
        # waits on a sample of the daemon. A path of its own rather than a
        # query, since the page's open-once rule counts endpoints by path.
        sub = self.path.partition("?")[0].rstrip("/").rsplit("/", 1)[-1]
        if sub == "stats" or q.get("stats", [""])[0]:
            return self._json(containers.stats_view(nid, seen))
        # /api/docker/images: the daemon's images and volumes, an
        # administrator's like every daemon-wide thing here.
        if sub == "images" or q.get("images", [""])[0]:
            if sess or not users.is_admin(me):
                return self._json({"error": "an administrator reads the daemon's images and volumes",
                                   "images": [], "volumes": [], "df": []}, 403)
            return self._json(containers.images_view(nid))
        with timing.timed("docker:manager_view"):
            got = containers.manager_view(nid, seen)
            # A project's view across every node its containers are on, each
            # row saying which: an instance put on a hosting node is listed
            # where the session that made it can find it.
            if where and len(where) > 1:
                for row in (got.get("instances") or []) + (got.get("containers") or []):
                    row.setdefault("node_name", devapp.node_name(nid))
                for other in where[1:]:
                    more = containers.manager_view(other, seen)
                    for k in ("instances", "containers"):
                        for row in more.get(k) or []:
                            row.setdefault("node_name", devapp.node_name(other))
                        got[k] = (got.get(k) or []) + (more.get(k) or [])
                    got["blind"] = bool(got.get("blind")) or bool(more.get("blind"))
            if places is not None:
                got = dict(got, nodes=[{"id": n, "name": devapp.node_name(n)} for n in places])
        # A node's daemon is asked through its agent: left as this account's
        # last answer, for a page that has read nothing yet (lastread).
        return self._json(lastread.keep(users.uid_of(me), urllib.parse.unquote(self.path), got))

    def _node_files_admin(self):
        """Whether the asker may use the file explorer: an administrator,
        signed in as themselves."""
        me = self._who() or {}
        return bool(users.is_admin(me)) and not me.get("session")

    def _get_node_files(self):
        """GET /api/node-files?node=&root=&path=: the node's roots, and
        with a root the folder's listing; an administrator's."""
        q = self._q()
        if not self._node_files_admin():
            return self._json({"error": "the file explorer is an administrator's"}, 403)
        nid, root = q.get("node", [""])[0], q.get("root", [""])[0]
        n = nodes.node(nid) if nid else None
        if not n or n.get("kind") != "agent":
            return self._json({"error": "no such node"}, 404)
        out = {"node": nid, "name": n.get("name") or nid, "roots": fileexplorer.roots(n),
               "serves": bool(((n.get("reported") or {}).get("files") or {}).get("port")), "live": n.get("live") is not False}
        # A node whose console switched root asks off answers no file
        # request: said once, as a thing switched off, and nothing asked.
        if (n.get("reported") or {}).get("root_off"):
            return self._json({**out, "roots": [], "off": fileexplorer.off_said(n)})
        if root:
            got, status = fileexplorer.act(self._principal(), True, nid, root, "list", path=q.get("path", [""])[0])
            if status != 200:
                # `gone`: the folder asked for is not there (deleted or
                # moved since), which the page says beside the way back up.
                return self._json({**out, "error": got.get("error") or f"the agent answered {status}", "gone": status == 404}, 200)
            out.update(got)
        return self._json(out)

    def _get_node_files_read(self):
        """GET /api/node-files/read?node=&root=&path=[&dl=1]: a file's
        bytes streamed from its node, a download or shown in the page;
        nothing it holds runs here (a page or a script is sent as text)."""
        q = self._q()
        if not self._node_files_admin():
            return self._json({"error": "the file explorer is an administrator's"}, 403)
        nid, root, path = q.get("node", [""])[0], q.get("root", [""])[0], q.get("path", [""])[0]
        tg = fileexplorer._target(True, nid, root)
        if tg.get("error"):
            return self._json(tg, 400)
        start = 0
        rng = re.fullmatch(r"bytes=(\d+)-", self.headers.get("Range") or "")
        if rng:
            start = int(rng.group(1))
        try:
            up = fileexplorer.open_request(tg, {"op": "read", "root": root.rstrip("/"), "path": path, "from": start})
        except OSError as e:
            return self._json({"error": f"{tg['node'].get('name')} did not answer: {e}"}, 502)
        try:
            status, hdr, rest = fileexplorer.read_head(up)
            if status != 200:
                return self._json(fileexplorer.read_json(up, hdr, rest), status)
            name = path.rstrip("/").rsplit("/", 1)[-1] or "file"
            length, size = int(hdr.get("content-length") or 0), int(hdr.get("x-size") or 0)
            self.send_response(206 if rng else 200)
            if q.get("dl", [""])[0]:
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(name))
            else:
                ctype = fileexplorer.shown_as(name)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Disposition", "inline; filename*=UTF-8''" + urllib.parse.quote(name))
                if ctype != "application/pdf":
                    self.send_header("Content-Security-Policy", "sandbox; default-src 'none'; img-src 'self'; media-src 'self'; style-src 'unsafe-inline'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Accept-Ranges", "bytes")
            if rng:
                self.send_header("Content-Range", f"bytes {start}-{max(start, size - 1)}/{size}")
            self.send_header("Content-Length", str(length))
            self.end_headers()
            # A stream the node ends short of the length promised ends this
            # connection with it: kept, the client would wait on it for the
            # rest and read the next reply as the file's.
            kept, self.close_connection = self.close_connection, True
            if rest:
                self.wfile.write(rest[:length])
            left = length - len(rest[:length])
            while left > 0:
                got = up.recv(min(1 << 20, left))
                if not got:
                    break
                self.wfile.write(got)
                left -= len(got)
            if left == 0:
                self.close_connection = kept
        finally:
            up.close()
        return None

    def _node_files_upload(self):
        """POST /api/node-files/upload?node=&root=&path=&name=: the
        request's body, the file itself, streamed to its node a megabyte
        at a time; an administrator's, audited."""
        q = self._q()
        if not self._node_files_admin():
            return self._json({"error": "the file explorer is an administrator's"}, 403)
        if self._ws_refused():
            return None
        nid, root, path, name = (q.get(k, [""])[0] for k in ("node", "root", "path", "name"))
        n = self._content_length(missing=-1)
        if n < 0:
            return self._json({"error": "the upload says no length"}, 411)
        tg = fileexplorer._target(True, nid, root)
        if tg.get("error") or not fileexplorer.NAME.fullmatch(name or ""):
            self.close_connection = True
            return self._json(tg if tg.get("error") else {"error": "a file's name is needed, without a slash"}, 400)
        try:
            up = fileexplorer.open_request(tg, {"op": "write", "root": root.rstrip("/"), "path": path, "name": name,
                                                 "replace": q.get("replace", [""])[0] == "1"}, method="PUT", length=n)
        except OSError as e:
            self.close_connection = True
            return self._json({"error": f"{tg['node'].get('name')} did not answer: {e}"}, 502)
        try:
            left = n
            while left > 0:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                up.sendall(chunk)
                left -= len(chunk)
            status, hdr, rest = fileexplorer.read_head(up)
            got = fileexplorer.read_json(up, hdr, rest)
        except OSError as e:
            self.close_connection = True
            return self._json({"error": f"the upload to {tg['node'].get('name')} stopped: {e}"}, 502)
        finally:
            up.close()
        if status == 200:
            db.audit(self._principal(), "files-upload", f"{tg['node'].get('name')}:{root}/{path.strip('/')}/{name}"[:120], {"size": n})
        return self._json(got, status)

    def _node_files(self, req):
        """POST /api/node-files: mkdir, rename or delete (into the root's
        trash) on a node's root; an administrator's, audited."""
        got, status = fileexplorer.act(self._principal(), self._node_files_admin(), field(req, "node"), field(req, "root"),
                                       field(req, "action"), path=str(req.get("path") or ""), name=str(req.get("name") or ""),
                                       dest=str(req.get("dest") or ""))
        return self._json(got, status)

    def _get_vms(self):
        """GET /api/vms: the VMs of the projects this account may read
        them on (a session: its own), the OS catalog and the VM hosts."""
        me = self._who() or {}
        sess = me.get("session") or ""
        if sess:
            seen = {sess}
        else:
            seen = {p for p in project_names(me) if roles.level_of(me, "vms", p)}
        # A VM whose repository is gone is in no project (the operator, 26
        # Oct): an administrator's to see and act on, under No project.
        gone = set()
        if not sess and users.is_admin(me):
            gone = {v.get("project") or "" for v in vms.view()} - {""}
            gone = {p for p in gone if not registry.is_project(p) and p != vms.MACHINE}
            seen |= gone
            # ...and the machine's own VMs, always offered to
            # an administrator, with or without one yet.
            seen.add(vms.MACHINE)
        # Which of them it may change, for the page's buttons: the server
        # refuses the rest whatever is pressed.
        can = {p: "write" if sess or p in gone or p == vms.MACHINE or roles.level_of(me, "vms", p) == "write" else "read" for p in seen}
        # ...and on which it may take a Console from whoever has it: the
        # project's owner's and the administrators'.
        uid = users.uid_of(me) or ""
        take = {p: not sess and can[p] == "write" and (users.is_admin(me) or (uid and membership.owner_of(p) == uid))
                for p in seen}
        out = vms.payload(seen)
        # ...and whether it may change each host, for the page's gear: the
        # setting behind it is the node's, and refused as any other of its is.
        for h in out["hosts"]:
            h["may"] = not sess and not users.may_instance(me, "nodes-write", h["id"], h["name"])
        return self._json(out | {"can": can, "take": take, "me": uid, "unowned": sorted(gone),
                                               # The domains libvirt has that AerieOS did not make:
                                               # an administrator's to read, nobody's to act on.
                                               "others": vms.others() if not sess and users.is_admin(me) else []})

    def _node_dials(self, sess):
        """The address a VM made a node dials this controller at. A person's
        is where their own request reached it, as Enroll node's script uses.
        A session's is the hostname the settings name and nothing its
        request says: a session writes its own headers, and the script an
        administrator then allows runs as root against that address."""
        if sess:
            return _page_url().rstrip("/")
        return (f"{'https' if self.headers.get('X-Forwarded-Proto') == 'https' else 'http'}://"
                f"{self.headers.get('Host') or ''}")

    def _vms(self, req):
        """POST /api/vms: new, start, stop, restart, remove, snapshot,
        revert, snapshot-rm. A person needs VMs Write on the project; a
        session acts on its own project alone, under its Make VMs dial
        (deny refuses, ask holds it for the administrators, auto does it)."""
        me = self._who() or {}
        sess = me.get("session") or ""
        project = field(req, "project") or sess
        action = field(req, "action")
        if action not in ("new", "iso-add", "iso-rm", "console-take", "vbios") + vms.ACTIONS:
            return self._json({"error": f"no such VM action: {action}"}, 400)
        # An installer's ISO onto a node, or off it: a person's, since
        # what it fetches is a whole system to install by hand.
        # Whether the asker administers, which a passthrough and a vBIOS need:
        # the server's word, never what the request says of itself.
        req = dict(req, _admin=bool(users.is_admin(me)) and not sess)
        if action in ("iso-add", "iso-rm", "vbios") and sess:
            return self._json({"error": "fetching an installer ISO onto a node is a person's, on the VMs page"}, 403)
        # One whose repository is gone is in no project, and an
        # administrator's alone; nothing new is made in it.
        orphan = (bool(project) and not registry.is_project(project) and not sess and users.is_admin(me)
                  and action not in ("new", "iso-add", "iso-rm")
                  and any(v.get("project") == project for v in vms.view([project])))
        # The machine's own: an administrator's, with or without one yet.
        machine = project == vms.MACHINE and not sess and users.is_admin(me)
        if not project or not (registry.is_project(project) or orphan or machine):
            return self._json({"error": "which space's VM? name one"}, 400)
        req = dict(req, ctl=self._node_dials(sess))
        # A VM made a node is a new node: Nodes Write on every node, as
        # Enroll node asks (Nodes Write on any one node passed).
        if req.get("node_agent") is True and not sess and self._refused_on_node("nodes-write", ""):
            return
        if sess:
            if self._session_elsewhere(project, f"a session works on {sess}'s VMs alone, not {project}'s"):
                return
            if self._session_held("vms-write", sess):
                return
            if req.get("node_agent") is True and prefs.get(sess)["makevms"] != "deny" and not req["ctl"]:
                return self._json({"error": "this controller has no hostname in its settings for a node to dial: "
                                            "a person makes the VM a node, on the VMs page"}, 409)
            if req.get("node_agent") is True and prefs.get(sess)["makevms"] != "deny":
                # A node is the administrators' to add: asked of them whatever
                # the dial says, and made by whoever allows it.
                return self._result(phone.ask_vm(field(req, "why") or f"new {field(req, 'name')}, made a node", sess, req,
                                                 asker_name=(me.get("name") or "")))
            mode = prefs.get(sess)["makevms"]
            if mode == "deny":
                return self._json({"error": f"{sess}'s settings say an agent may not make or change VMs "
                                            "(Make VMs is deny): a person changes that in the space's settings"}, 403)
            # A USB device to a VM is held for a person whatever the dial
            # says: a device can be a disk or a key.
            if mode == "ask" or action in ("usb-give", "usb-take"):
                r = phone.ask_vm(field(req, "why") or f"{action} {field(req, 'name')}", sess, req,
                                 asker_name=(me.get("name") or ""))
                return self._result(r)
            return self._result(_vm_do(f"session:{sess}", sess, req, True))
        if self._refused("vms-write", project):
            return
        why = self._not_on_list(me, project)
        if why:
            return self._json({"error": why}, 403)
        if action == "console-take":
            return self._console_take(me, project, field(req, "name"))
        return self._result(_vm_do(self._principal(), project, req, False))

    def _console_take(self, me, project, name):
        """A VM's Console taken from whoever has it, by the project's owner or
        an administrator: a minute's grant the console proxy honors, and a
        notice to each person it is taken from."""
        uid = users.uid_of(me) or ""
        if not (users.is_admin(me) or (uid and membership.owner_of(project) == uid)):
            return self._json({"error": "taking a VM's Console from whoever has it is the space's owner's or an "
                                        "administrator's; its Screen can be shared instead"}, 403)
        key = f"{project}/{name}"
        vms.take(uid, key)
        by = me.get("name") or self._principal()
        for huid, _ in vms.holders(key, "console", but=uid):
            if huid:
                notices.add(huid, f"{by} took {name}'s Console in {project} from you", level="warn")
        return self._json({"ok": True})

    def _get_project_job(self):
        """GET /api/project-job."""
        if self._refused("create"):
            return None
        return self._json(projects.job())

    def _get_trash(self):
        """GET /api/trash: what in the bin this account may manage, each item
        asked of the space it was in (Space
        settings Write on any space listed, restored and purged every
        space's)."""
        if self._refused("trash"):
            return None
        return self._trash_list()

    def _trash_why(self, name):
        """Why this account may not restore or purge the repository `name` in
        the bin, or "": Space settings Write on the space it was in, or held
        Everywhere where that space is gone."""
        was = registry.last_project(projects.restore_dir(name))
        return users.may(self._who(), "trash", was) if registry.is_repos(was) else users.may(self._who(), "trash-any")

    def _get_claude_now(self):
        """GET /api/claude-now."""
        if not (name := self._project_asked()):
            return
        return self._json({"model": claude_model_now(WORKSPACE / name, users.uid_of(self._who()))})

    def _get_todo(self):
        """GET /api/roadmap."""
        if not (name := self._project_asked()):
            return
        return self._json({"project": name} | roadmap.panel(name, sessions_anywhere(),
                                                            users.tmux_prefix(self._who())))

    def _get_rules(self):
        """GET /api/rules."""
        if not (name := self._project_asked()):
            return
        # With the number a Save is checked against: read in the same
        # answer as the rules, so the two cannot describe different moments.
        who = self._who() or {}
        # Whether this person may change the global rules themselves, which
        # the notebook offers beside the project's own switch for each.
        admin = users.is_admin(who)
        return self._json(rules.payload(name) | {"rev": rules.rev(name), "may_global": admin})

    def _get_global_rules(self):
        """GET /api/global-rules."""
        # Readable by anybody signed in, because it is the same text their
        # sessions are already handed. Hiding it would only make the Briefing
        # tab unable to say where a rule came from.
        return self._json({"rules": rules.globals_now(), "max": rules.MAX_RULES})

    def _get_preamble(self):
        """GET /api/preamble."""
        # What a session started here is handed, exactly: the Briefing tab
        # shows it so the block is a thing a person can read rather than
        # something that only exists inside a launcher. Readable by anyone
        # who can see the project: it is their own rules, roadmap and
        # bugs, already on the three tabs beside it.
        q = self._q()
        if not (name := self._project_asked(query=q)):
            return
        # The asker's own reply style rides the block, as it does for the
        # session bb-tty starts for them.
        mine = prefs.all_for_user(users.uid_of(self._who())).get(name) or {}
        if q.get("topic"):
            # One topic of the briefing, what aerie help TOPIC prints.
            t = preamble.topic(name, q["topic"][0].strip().lower()[:40])
            if t is None:
                return self._json({"error": "no such topic"}, 404)
            return self._json({"project": name, "topic": q["topic"][0], "text": t})
        # The reader's own memories ride it as a Claude session of theirs gets them.
        return self._json(preamble.payload(name, reply=mine.get("reply") or "", asks=mine.get("asks") or "",
                                           uid=users.uid_of(self._who())))

    def _get_brief(self):
        """GET /api/brief: brief.view, the brief waiting in a project's tree
        and the one kept after it left, for a project this account sees."""
        if not (name := self._project_asked()):
            return
        return self._json(brief.view(name, users.whose(self._who())))

    def _brief(self, req):
        """POST /api/brief: the first Start agent press's Build it and
        Start without it, and a session's take as it starts: brief.verb,
        behind the gates here."""
        if not (name := self._project_asked(req)):
            return
        who = self._who() or {}
        # A take is a session starting on its own project; the dialog's two
        # change the project's tree, so they are asked of an account that
        # works on it.
        if field(req, "action") != "take" and self._readonly(name):
            return
        return self._json(*brief.verb(name, req, users.whose(who), who.get("name") or "somebody",
                                      bool(who.get("session"))))

    def _get_design(self):
        """GET /api/design: design.view, a project's design language, its
        pages and the vocabulary they are drawn from, for a project this
        account sees; a session reads it too, through aerie design."""
        q = self._q()
        if not (name := self._project_asked(query=q)):
            return
        # ?show= is aerie design's: the words rather than the record, so a
        # session prints what the tab shows and nothing is assembled twice.
        show = q.get("show", [""])[0]
        if show:
            text, err = design.text_for(name, show)
            return self._json({"error": err} if err else {"text": text}, 404 if err else 200)
        return self._json(design.view(name))

    def _design(self, req):
        """POST /api/design: a Design section's Save of the language and the
        pages, and the file written into the tree: design.verb, for an
        account that works on the project."""
        if not (name := self._project_asked(req, write=True)):
            return
        who = self._who() or {}
        req["mine"] = users.tmux_prefix(who)
        return self._json(*design.verb(name, req, who.get("name") or "somebody",
                                       bool(who.get("session"))))

    def _get_wiki(self):
        """GET /api/wiki: the project's wiki (wiki.view), or one page of it
        with ?page=, for an account that sees the project; a session reads
        it too, through aerie wiki."""
        q = self._q()
        if not (name := self._project_asked(query=q)):
            return
        no = wiki.hidden_for(name, bool((self._who() or {}).get("session")))
        if no:
            return self._json({"error": no}, 403)
        pg = q.get("page", [""])[0]
        if pg:
            try:
                return self._json(wiki.page(name, pg))
            except wiki.Refused as e:
                return self._json({"error": str(e)}, 404)
        return self._json(wiki.view(name))

    def _get_ci_runs(self):
        """GET /api/ci-runs: a project's runs on GitHub's own runners, or
        with ?run=N (0 the newest finished) that run's jobs and the end of
        each failed job's log (cilogs), for an account that sees the
        project; a session reads it through aerie ci-log."""
        q = self._q()
        if not (name := self._project_asked(query=q)):
            return
        run = q.get("run", [""])[0]
        if run and not run.isdigit():
            return self._json({"error": "a run is named by its number"}, 400)
        try:
            return self._json(cilogs.log(name, int(run)) if run else cilogs.runs(name))
        except cilogs.Refused as e:
            return self._json({"error": str(e)}, 409)

    def _get_ci_watch(self):
        """GET /api/ci-watch: what the last look at a project's CI found
        (ciwatch.read), for an account that sees the project."""
        if not (name := self._project_asked()):
            return
        return self._json(ciwatch.read(name))

    def _ci_watch(self, req):
        """POST /api/ci-watch: look at a project's CI now (ciwatch.look),
        for an account that sees the project; the answer is what it found.
        A look already going is waited for CI_WATCH_WAIT_S at most, and the
        answer is then what the last look kept, so one that hangs does not
        hold a thread for every press after it."""
        if not (name := self._project_asked(req)):
            return
        # One already looking: this waits for it, then looks itself.
        end = time.monotonic() + CI_WATCH_WAIT_S
        while not ciwatch.claim(name):
            if time.monotonic() >= end:
                return self._json(ciwatch.read(name))
            time.sleep(0.5)
        try:
            return self._json(ciwatch.look(name))
        finally:
            ciwatch.release(name)

    def _get_wiki_export(self):
        """GET /api/wiki-export: the wiki as a zip of its Markdown pages,
        whether or not the project has a remote."""
        if not (name := self._project_asked()):
            return
        try:
            fname, data = wiki.export_zip(name)
        except wiki.Refused as e:
            return self._json({"error": str(e)}, 404)
        return self._attachment(fname, data, "application/zip")

    def _wiki(self, req):
        """POST /api/wiki: a page saved, removed or renamed, and the wiki
        pushed to or pulled from the forge's (wiki.verb), for an account
        that works on the project. A session's writes go through the
        project's dial, Agents may: Write the wiki."""
        if not (name := self._project_asked(req, write=True)):
            return
        who = self._who() or {}
        ident = users.git_identity(who, name) or {}
        author = {"name": ident.get("name") or who.get("name") or "somebody", "email": ident.get("email") or ""}
        return self._json(*wiki.verb(name, req, author, bool(who.get("session"))))

    def _get_notebook_history(self):
        """GET /api/notebook-history?project=&parts=rules,design,memory,wiki: the
        changes to those parts of the notebook, merged newest first with
        their ids (undo.history), for an account that sees the space."""
        if not (name := self._project_asked()):
            return
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        one = lambda k: (q.get(k) or [""])[0]                                     # noqa: E731
        want = [p for p in one("parts").split(",") if p in ("roadmap", "bugs", "rules", "design", "memory", "wiki")]
        who = self._who() or {}
        acct = users.account_of(who) or {}
        return self._json({"history": undo.history(name, want, str(acct.get("name") or ""),
                                                   since=one("since"), find=one("find"), limit=one("limit"))})

    def _undo(self, req):
        """POST /api/undo: one change to the notebook taken back by its id
        (undo.verb), for an account that works on the space; a session's
        through the space's Agents may dial for that part, its own always."""
        if not (name := self._project_asked(req, write=True)):
            return
        who = self._who() or {}
        acct = users.account_of(who) or {}
        ident = users.git_identity(who, name) or {}
        author = {"name": ident.get("name") or who.get("name") or "somebody", "email": ident.get("email") or ""}
        # The asking session's agent, as aerie undo sends it, picks which of
        # the account's sessions "its newest change" means; what it may undo
        # is the account's either way.
        return self._json(*undo.verb(name, req, session=bool(who.get("session")),
                                     who=str(acct.get("name") or ""), agent=field(req, "agent"),
                                     home=home_for(users.whose(who)), author=author))

    def _get_codebase(self):
        """GET /api/codebase."""
        # What git tracks in the project, by language: the Briefing
        # tab's first section. Tracked files only, cached by commit.
        if not (name := self._project_asked()):
            return
        return self._json(codebase.payload(name))

    def _get_pending(self):
        """GET /api/pending."""
        if not (name := self._project_asked()):
            return
        return self._json(pending.payload(name))

    def _get_memory(self):
        """GET /api/memory."""
        # Against what this account may see, like every read above it:
        # this one passed the name straight through (bug #68).
        if not (name := self._project_asked()):
            return
        got = memory.payload(name, sessions_anywhere(),
                             home=home_for(users.whose(self._who())), prefix=users.tmux_prefix(self._who()))
        return self._json(got if got is not None
                          else {"error": refusals.NO_SPACE}, 400 if got is None else 200)

    def _get_tests(self):
        """GET /api/tests."""
        if not (name := self._project_asked()):
            return
        return self._json(testreg.payload(name))

    def _get_bugs(self):
        """GET /api/bugs."""
        if not (name := self._project_asked()):
            return
        return self._json(bugs.payload(name))

    def _get_pubkeys(self):
        """GET /api/pubkeys."""
        # The shielded agent's public halves, for the New project dialog:
        # picking one selects it for the clone, and showing it is how the
        # operator gets it onto GitHub's deploy-key page in the first
        # place. Public keys are the shareable part: nothing here can
        # reach the private material, by construction. `pat` rides along
        # so the dialogs can say whether a deploy key is optional (a PAT
        # covers https) or the only way a push can authenticate. The
        # dialog is an administrator's, and so is this.
        if self._refused("create"):
            return None
        # The forge catalog rides along rather than costing a fetch of its
        # own: the dialog that wants the keys is the dialog that wants the
        # list of hosts, and it is drawn once from one answer. `hosts` is
        # what the operator has already said their own servers run, so the
        # clone form knows not to ask a question it has the answer to.
        # ...and the directories a new project may not have, so the name
        # field can say before Create when its folder will be numbered.
        return self._json({"keys": agent_keys(), "pat": gh_authed(),
                           "forges": forges.catalog(),
                           "hosts": forges.known(),
                           "dirs": registry.taken_dirs()})

    def _read_json(self):
        """The body, once. Read here rather than in each handler: doing it
        after dispatch is how the request stream ends up consumed twice or
        not at all. None means an answer was already sent."""
        n = self._content_length(bad=None)
        if n is None:
            self._json({"error": "bad request"}, 400)
            return None
        try:
            most = MAX_BODY_FOR.get(self.path.partition("?")[0], MAX_BODY)
            if not 0 <= n <= most:
                self._json({"error": f"body too large: {n} bytes, and this takes {most}"}, 413)
                return None
            body = self._read_body(n)
            if body is None:
                return None
            req = json.loads(body or b"{}")
        except (ValueError, TypeError):
            self._json({"error": "bad request"}, 400)
            return None
        if not isinstance(req, dict):
            self._json({"error": "bad request"}, 400)
            return None
        return req

    def _post(self):
        # Before the credential check, because there is nothing to check
        # against yet, and closed by its own effect the moment there is.
        if osinstall.asked() and self.path.split("?")[0].startswith(("/install", "/setup", "/login")):
            return self._install_post()
        if self.path.split("?")[0] == "/setup":
            return self._setup_post()
        if self.path.split("?")[0] == "/setup/move":
            return self._setup_move_post()
        if self.path.split("?")[0] == "/setup/restore":
            return self._setup_restore_post()
        if self.path.split("?")[0] == "/setup/restore-pool":
            return self._setup_restore_pool()
        if self.path.split("?")[0].startswith("/api/v1/move/"):
            return self._move_peer()
        # Moved: read-only from here on, the move's own verbs aside.
        if move.moved_to() and self.path.split("?")[0].startswith("/api/") and not self.path.split("?")[0].startswith("/api/v1/agent/") \
                and self.path.split("?")[0] not in ("/api/move", "/api/profile"):
            return self._json({"error": f"this controller moved to {move.moved_to()}: it is read-only now; should the new home be lost, "
                                        "its bundle still downloads from Controller settings and lands on a fresh install", "moved": True}, 409)
        # A sign-in posted by another site's page would sign this browser
        # into that site's own account here, where what the visitor then
        # saves lands with it: only this dashboard's own pages post one.
        if self.path.split("?")[0] in ("/login", "/login/2fa", "/login/passkey") and self._sign_in_elsewhere():
            return self._json({"error": "a sign-in is made on this dashboard's own page"}, 403)
        if self.path.split("?")[0] == "/login":
            return self._login_post()
        if self.path.split("?")[0] == "/login/2fa":
            return self._mfa_post()
        if self.path.split("?")[0] == "/login/passkey":
            return self._mfa_passkey()
        if self.path.split("?")[0].startswith("/api/v1/agent/"):
            # Its own door, before the operator's: an agent carries a node
            # token, never the dashboard credential (docs/nodes.md §8: the
            # controller holds nothing that logs in anywhere, and a node
            # holds nothing that opens this page).
            return self._agent()
        if self.path.split("?")[0].startswith("/api/v1/device/"):
            # A person's device has a door of its own as an agent does: its
            # token never opens the dashboard, and the dashboard's credential
            # is not what an app carries.
            return self._device()
        if self.path.split("?")[0] == "/api/csp-report":
            return self._csp_report()
        if not self._authed():
            return self._deny()
        why = self._post_cross_site()
        if why:
            return self._json({"error": why}, 403)
        if self._two_factor_gate(self.path.split("?")[0]):
            return None
        # The bodies that are not JSON, each streamed by its handler and never
        # read into memory: an archive to start a space from, an installer's
        # ISO for a VM host, a move's bundle, a file put on a machine. A door
        # ahead of the JSON read, held to the route record like every other
        # route: none is a session's, a switched-off feature refuses it, and
        # the audit has its row before the body is taken.
        if (door := STREAMED_DOORS.get(self.path.split("?")[0])):
            path = self.path.split("?")[0]
            if (why := route_gate(door, self._who())):
                return self._json({"error": why}, 403)
            if self._feature_off("POST", path, {}):
                return None
            if not NODES_DOWN:
                q = self._q()
                db.audit(self._principal(), path, str(next((q[k][0] for k in ("project", "node", "name") if q.get(k)), ""))[:120], {})
            return getattr(self, door)()
        req = self._read_json()
        if req is None:
            return None

        path = self.path.split("?")[0]
        # A feature this install switched off: refused here, whatever
        # drew the button, with the install's own sentence.
        if self._feature_off("POST", path, req):
            return None
        for how, route, name in POST_ROUTES:
            if (path == route) if how == "exact" else path.startswith(route):
                if (why := self._work_refused(route, str(req.get("project") or ""))):
                    return self._json({"error": why}, 400)
                if (why := route_gate(name, self._who(), field(req, "action"))):
                    return self._json({"error": why}, 403)
                if (old := self._client_too_old(route)):
                    return self._json(old, 426)
                # What a write to the notebook or the settings means for the
                # sessions is recorded before its reply goes, not after: the
                # reply is what lets a session send its next prompt, and one
                # that overtook the record was told about its own write as
                # somebody else's. So the reply is held until then.
                # A design rendered from a record (aerie design file --from)
                # writes nothing, so it marks nothing seen.
                own = (any(path.startswith(r) for r in OWN_WRITE_ROUTES)
                       and not (path.startswith("/api/design") and req.get("action") == "render"))
                self._held = [] if own else None
                # What stood before a session's write, so only what moved
                # across it is marked seen, as the relay does: marked whole,
                # a history read or a refused save also marked a rule the
                # operator had just rewritten, and the session was never told.
                pre = (self._who() or {}) if own else {}
                before = _seen_now(pre["session"], pre) if pre.get("session") else None
                try:
                    out = getattr(self, name)(req)
                    if own:
                        # A session's own write to its project's notebook or
                        # settings is seen by it as it lands (session_seen_note).
                        # The token's own uid, as the hook reads it: uid_of answers
                        # "" for a session on purpose, and that is the per-account
                        # stores' rule, not this one's.
                        who = self._who() or {}
                        if who.get("session"):
                            session_mark_own(who["session"], users.seat_of(who), who, since=before)
                        elif path.startswith("/api/memory") and _memory_written(req, self._held):
                            _mem_edited(field(req, "project"))
                finally:
                    held, self._held = self._held, None
                    self._audit_post(path, req, held)
                for obj, code, cookie in held or ():
                    self._json(obj, code, cookie=cookie)
                return out
        self._json({"error": "not found"}, 404)

    def _audit_post(self, path, req, held):
        """Door 2, at the one funnel every mutation passes: when, who, what,
        on what, with a parameter digest, never the parameters, which carry
        tokens and env text. The principal is the signed-in account
        (`user:<name>`), a string so that another way of signing in is a new
        way to fill it in and not a new row shape; anything holding an
        account's credential writes as that account, since the server
        cannot tell the person from the session they started.

        Written once the route's handler has answered, and not for a post
        it refused (AUDIT_REFUSALS): a path that is no route, a route the
        dispatcher's gate refuses and one its handler does leave no row, so
        an account that may not cannot fill the trail and push what was
        done out of it. A handler that raised, or answered nothing, has its
        row."""
        if NODES_DOWN or _quiet_post(path, req):
            return
        code = held[-1][1] if held else (self._sent or {}).get("code", 0)
        if code in AUDIT_REFUSALS:
            return
        act = path + (":" + str(req["action"])[:40] if isinstance(req.get("action"), str) else "")
        db.audit(self._principal(), act, str(req.get("project") or req.get("name") or req.get("id") or "")[:120], req)

    def _reset(self, req):
        """POST /api/reset: start over at onboarding (settings.reset), and the
        dashboard re-executes itself so the next page is Create the owner.
        The confirm word is the whole of the safety: this is an
        administrator typing "reset" into a red box."""
        if self._refused("controller"):
            return None
        if str(req.get("confirm") or "") != "reset":
            return self._json({"error": "type reset to confirm; nothing was changed"}, 400)
        # The nodes to un-enroll first: each uninstalled
        # and retired before anything is moved, since the record of them is
        # what moves, and the reset follows once every one has reported.
        ids = [str(x) for x in (req.get("unenroll") or []) if isinstance(x, str)]
        if ids:
            with _reset_lock:
                if _reset_job.get("running"):
                    return self._json({"error": "a reset is already under way"}, 409)
                rows = nodes.reset_unenroll(self._principal(), ids, req.get("stores") is True)
                bad = [x for x in rows if x["error"]]
                if bad:
                    return self._json({"error": "; ".join(f"{x['name']}: {x['error']}" for x in bad),
                                       "nodes": rows}, 409)
                _reset_job.clear()
                _reset_job.update(running=True, nodes=rows, error="", started=time.time())
            threading.Thread(target=_reset_after, args=(self._principal(),), daemon=True).start()
            return self._json({"ok": True, "unenrolling": rows})
        r, status = settings.reset(STATE)
        if status != 200:
            return self._json(r, status)
        print(f"dashboard: {self._principal()} reset this controller; the old state is in "
              f"{r['moved_to']}" + (f"; kept: {', '.join(r['kept'])}" if r["kept"] else ""), flush=True)
        threading.Timer(1.0, lambda: os.execv(sys.executable, sys.orig_argv)).start()
        return self._json(r)

    def _checks_post(self, req):
        """POST /api/checks {kind}: Check for updates, for one of the update checks
        under Controller settings (checks.py). An administrator's."""
        if self._refused("controller"):
            return
        r = checks.run_now(str(req.get("kind") or ""))
        return self._result(r)

    def _catalog_mirror_post(self, req):
        """POST /api/catalog-mirror {action: import, archive} or {action:
        forget}: the vetted catalog's mirror under Controller settings,
        its archive taken through /api/upload-archive. An
        administrator's."""
        if self._refused("controller"):
            return
        action = field(req, "action")
        if action == "import":
            r = catalogmirror.take(field(req, "archive"), time.time())
        elif action == "forget":
            r = catalogmirror.forget()
        else:
            return self._json({"error": "a mirror is imported or forgotten"}, 400)
        return self._json(r | {"mirror": catalogmirror.held()}, 400 if r.get("error") else 200)

    def _settings_post(self, req):
        """POST /api/settings."""
        # The Settings tab's fields: an administrator's, validated
        # and applied by the store; the answer is the tab's next drawing.
        if self._refused("controller"):
            return
        want = req.get("set") if isinstance(req.get("set"), dict) else {}
        # Finish on the setup page: the first node is the one step
        # that cannot wait, so it is checked here and not only on the page.
        # Maintenance mode is the owner's alone: an administrator who switched
        # it on would be kept out by it.
        if ("maintenance_mode" in want and want["maintenance_mode"] != settings.get("maintenance_mode")
                and not users.is_owner(self._who())):
            return self._json({"error": "only the owner switches maintenance mode"}, 403)
        # Turning it on ends everybody else's sessions and terminals:
        # asked first, with each listed and what it is
        # doing, and ended once the owner says yes.
        ending = []
        if want.get("maintenance_mode") is True and not settings.get("maintenance_mode"):
            ending = others_sessions()
            if not req.get("confirmed"):
                return self._json({"error": "maintenance mode asks first", "confirm": "maintenance",
                                   "sessions": [{k: r[k] for k in ("who", "project", "what", "state", "node")}
                                                for r in ending]}, 409)
        if want.get("setup_done") is True and not settings.get("setup_done") and not setup_node():
            own = BARE_METAL and any(nodes.own_machine(n) and n.get("state") != "retired" for n in nodes.node_list())
            return self._json({"error": "this machine is still being set up as a node: Finish waits for it to "
                                        "answer" if own else
                               "enroll a node that runs sessions first: Finish needs one enrolled and "
                               "answering, and not hosting only"}, 409)
        finishing = want.get("setup_done") is True and not settings.get("setup_done")
        r = settings.set_many(req.get("set") or {})
        if r.get("error"):
            return self._json(r, 400)
        # A service's token given or cleared, for Connected services.
        for k in CONNECTED_SETTINGS:
            if isinstance(req.get("set"), dict) and k in req["set"]:
                (connections.added("setting", k, by=self._principal()) if req["set"][k]
                 else connections.gone("setting", k))
        if finishing:
            # Finished once is finished for a landing: the setting
            # may be turned back, the mark of the Finish is not.
            with contextlib.suppress(OSError):
                (Path(STATE) / SETUP_FINISHED).write_text(str(int(time.time())))
            move.drop_setup_token()
        if ending and settings.get("maintenance_mode"):
            end_others_sessions(ending)
            r["ended"] = len(ending)
        # The home tunnel follows its settings at once: the process
        # started, restarted or stopped, and with an API token the hostname's
        # record and the tunnel's rules written; what happened rides back.
        # An app switched on is fetched, and one switched off dropped, now
        # rather than at the next daily look.
        if any(k.startswith("apps_") for k in want):
            apps.check_now()
        # Sideloaded agents offered or no longer: the nodes' bundle carries
        # each offered agent's adapter, so it is made again now.
        if "sideload_agents" in want:
            toolchains.refresh_packs()
        if any(k in ("tls_mode", "tls_host", "tls_email") for k in want):
            # The connection as set now: the install's own
            # certificate made for the hostname and the addresses the page
            # is reached at, or TLS off.
            r["tls"] = tls.apply(settings.get, names=_tls_names(self.headers.get("Host", "")))
        if any(k in TUNNEL_SETTINGS for k in want):
            r["tunnel"] = tunnel.apply()
            if settings.secret("cf_api_token") and settings.secret("tunnel_token") and settings.get("tunnel_host"):
                r["published"] = tunnel.publish(settings.secret("cf_api_token"))
        return self._json(r | settings.payload())

    def _prefs_post(self, req):
        """POST /api/prefs: a project's settings dialog, saved by
        prefs.dialog_saved once each thing the save would change has been
        asked for: prefs.SAVE_ASKS says what each change asks and what it
        refuses, in the order they are asked here."""
        name = field(req, "project")
        # Nobody may change a project they cannot see or have not taken on.
        if self._not_project(name):
            return
        if self._readonly(name):
            return None
        for ask, changes, on, fits in prefs.SAVE_ASKS:
            if not changes(name, req):
                continue
            if ask == "node":
                if self._refused_nodes(on(name, req)):
                    return None
            elif ask == "owner":
                if (self._who() or {}).get("role") != "owner":
                    return self._json({"error": prefs.OWNER_ONLY}, 403)
            elif ask and (self._refused(ask[len("space:"):], name) if ask.startswith("space:") else self._refused(ask)):
                return None
            if fits and (no := fits(name, req)):
                return self._json(*no)
        return self._json(*prefs.dialog_saved(name, req, users.uid_of(self._who())))

    def _nodes(self, req):
        """The Nodes page's verbs. Thin on purpose: an administrator's, and
        nodes.verb says what each one means and writes its audit row.

        Each held to the instance it touches: a node's verbs to Nodes
        Write on that node, and making one (add, the VM's XML) to Nodes
        Write on every node; a runner's to CI runner Write on that runner,
        a new one to it on every runner. A runner is a person's to change,
        as the node verbs it used to be gated with are."""
        me, act, nid = self._who() or {}, field(req, "action"), field(req, "id")
        nname = ((nodes.node(nid) or {}).get("name") or nid) if nid and not NODES_DOWN else nid
        if act in ("runner", "runner-token", "runner-forget"):
            slot = (nodes.runner_slot(field(req, "url").strip()) if act == "runner-token"
                    else re.sub(r"[^a-z0-9.-]", "", field(req, "slot"))[:60])
            have = {r["slot"] for r in runners.listing() if r["id"] == nid} if not NODES_DOWN else set()
            why = users.may_instance(me, "runner", f"{nid}/{slot}" if slot in have else "", f"{slot} on {nname}")
        else:
            why = users.may_instance(me, "nodes-write", "" if act in ("add", "vm-xml") else nid, nname)
        # Enrolling one again acts on the node it names, whose tokens it
        # revokes and mints anew: asked of that node too
        # (asked of `id` alone, a role on one node re-enrolled another).
        if not why and act == "enroll" and (again := field(req, "node")):
            why = users.may_instance(me, "nodes-write", again, ((nodes.node(again) or {}).get("name") or again) if not NODES_DOWN else again)
        if why:
            return self._json({"error": why}, 403)
        if NODES_DOWN:
            return self._nodes_down()
        # The release check, now: the newest published release
        # read again, for the Updates section's Check now.
        if act == "release-check":
            return self._json({"ok": True, **releasecheck.check()})
        # A held start lifted, or the next one armed.
        if act == "start-held":
            r = held.start(self._principal())
            if r.get("ok") and not r.get("note"):
                db.audit(self._principal(), "start-held", "", {})
            return self._result(r)
        if act == "hold-next":
            return self._json(held.arm_next(req.get("on") is not False))
        # The containers another system ran, as compose files to import
        # (adoptapps.py): each one's row, and the networks they joined.
        # The files themselves are GET /api/old-compose.
        if act == "adopt-apps":
            own = nodes.node(_own_node_id() or "") if BARE_METAL else None
            if not own:
                return self._json({"error": "the old system's containers are read on the controller's own machine (a bare-metal install)"}, 400)
            if field(req, "op") != "plan":
                return self._json({"error": "an adopt-apps op is plan: each container is imported from its compose file (GET /api/old-compose)"}, 400)
            return self._json({"ok": True, **adoptapps.rows(firstboot.kept_config(), (own.get("reported") or {}).get("adopted") or {})})
        got = nodes.verb(self._principal(), req)
        # A node that left is a node the Doctor's cached verdict may still
        # name, for up to its half hour: the next run starts now, on its own
        # thread, so the card stops saying a daemon nobody can reach.
        if req.get("action") in ("retire", "discard", "uninstall") and isinstance(got[0], dict) and got[0].get("ok"):
            threading.Thread(target=doctor.refresh, name="doctor-after-node", daemon=True).start()
            # ...and its scanners' record and the reports it sent up go with
            # it, or the Analysis findings kept reading a node nobody has.
            if req.get("id"):
                scanners.forget_node(req["id"])
        return self._json(*got)

    def _jobs(self, req):
        """The Jobs page's one verb, and where `aerie run`, `aerie build`, `aerie test`
        and `aerie emu` land from the controller (nodes.run_job). A queued job
        is ended; a running one is flagged and its runner told, and the row
        moves when the runner reports that it stopped, which is when it
        did."""
        if NODES_DOWN:
            return self._nodes_down()
        act = field(req, "action")
        if act == "tests":
            return self._jobs_tests(req)
        if act in ("run", "emu"):
            # Never from a session, which SESSION_ACTIONS holds at the
            # gate: a session is on its project's node and runs these verbs
            # where it is, inside its view; a job runs as the node's enrolled
            # account, outside every view and in the docker group, so a
            # session token that could queue one would read every project on
            # the machine and be root on it. Measured on a node, 16 Sep.
            # ...nor from an account without the right: the same job queued with
            # a password instead of a token is the same command in the same
            # docker group. Nothing on the page queues one for a plain user; bb
            # on the controller does, for an administrator.
            if self._refused("jobs"):
                return
            name = field(req, "project")
            if self._not_project(name):
                return None
            # ...and by grant on the node the job would run on:
            # the one named, else the project's primary, as run_job
            # picks it.
            pf = prefs.get(name) or {}
            on = field(req, "node") or pf.get("node") or (pf.get("nodes") or [""])[0]
            if self._refused_on_node("jobs", on):
                return
            return self._json(*nodes.run_job(name, req, self._principal()))
        if act != "cancel":
            return self._json({"error": "unknown action"}, 400)
        # Whose it is (_job_cancel_why); a stranger's job and a missing one
        # answer alike.
        j = nodes.job(field(req, "id"), with_log=False)
        if not j or (why := self._job_cancel_why(self._who(), j)):
            return self._json({"error": why if j and why != "unseen" else "no such job of yours"}, 403)
        return self._result(jobs.cancel(self._principal(), field(req, "id")))

    def _jobs_tests(self, req):
        """A session's suites on its space's own test node: put to a person,
        whose Allow queues them (phone.ask_tests). A session's alone, and of
        a space it works in; a person queues the run itself."""
        me, name = self._who(), field(req, "project")
        if not me.get("session"):
            return self._json({"error": "a session asks for this; aerie run queues a job itself"}, 400)
        if self._not_project(name):
            return None
        if not users.may_work(me, name):
            return self._json({"error": "that space is not this session's"}, 403)
        run = nodes.suites_run(name, req)
        if run.get("error"):
            return self._json(run, 400)
        acct = users.account_of(me) or {}
        return self._result(phone.ask_tests(name, run, asker_uid=str(acct.get("uid") or ""), asker_name=str(acct.get("name") or ""),
                                            asker_admin=users.is_admin(acct)))

    def _job_cancel_why(self, me, j, mine=False):
        """Why this account may not cancel the job `j`, "" when it may:
        an administrator any; a session its own space's; a person one on a
        node they hold Jobs Write on, or one of a space they hold Spaces
        Write on, whose builds and tests these are
        (Accounts Write canceled every job and a reader of a space any
        of its own). "unseen" for a job this account does not read."""
        if users.is_admin(me or {}):
            return ""
        proj = j.get("project") or ""
        if (me or {}).get("session"):
            return "" if proj and users.may_work(me, proj) else "unseen"
        if mine is False:
            mine, _system = self._jobs_scope()
        if mine is not None and proj not in mine and not (j.get("node") and not users.may_node(me, "jobs", j["node"])):
            return "unseen"
        if j.get("node") and not users.may_node(me, "jobs", j["node"]):
            return ""
        if proj and not users.may(me, "work", proj):
            return ""
        return "your roles give no Jobs Write on its node and no Spaces Write on its space"

    def _claude_login(self, req):
        """A node saying what this account is signed in to Claude, or another
        coding agent, AS there, or that it is not: never the login itself, which stays on the
        machine that made it (claudegrant.py says why).

        Only a session token minted FOR an account speaks here (the one the
        terminal proxy stamps into a node-bound terminal's URL, or the one a
        sign-in job carries), and only for that account: the account is in
        the token, signed, not in a parameter. Which node is reporting is
        not taken from the request either: a sign-in job's token names the
        node it was queued on, and a session's names a project, whose node
        it is on. A machine that could name itself could report for another.
        """
        me = self._who()
        if not me:
            return self._json({"error": "not signed in"}, 401)
        uid = users.seat_of(me)
        if not uid:
            return self._json({"error": "a Claude sign-in is reported with a session token "
                                        "minted for an account, the one a node-bound "
                                        "terminal carries"}, 403)
        proj = me.get("session") or ""
        if proj.startswith("node:"):
            nid = proj[5:] if nodes.node(proj[5:]) else ""
        else:
            # The node this session was started on, which the project's
            # other nodes make a question: named by the session, and
            # believed only when it is one of the project's own.
            p = prefs.get(proj) or {} if proj else {}
            asked = field(req, "node")
            nid = asked if asked and asked in [p.get("node"), *(p.get("nodes") or [])] else p.get("node") or ""
        if not nid:
            return self._json({"error": "a sign-in is reported by a session on the "
                                        "node it happened on"}, 400)
        # ...and the other coding agents' beside Claude's: the
        # same report, said from the same check, kept in their own record.
        agent = str(req.get("agent") or agents.default_id())
        if not any(a.id == agent and a.signs_in for a in agents.rows()):
            return self._json({"error": f"no coding agent called '{agent[:20]}' signs in"}, 400)
        signed_in = bool(req.get("signed_in", True))
        if not signed_in and claudegrant.sealed_on(((nodes.node(nid) or {}).get("reported") or {}).get("tokseal"), uid, agent):
            # The node holds this account's sealed sign-in (its census says
            # so), which its next terminal there opens again: a check that
            # could not see it, its copy closed, is not a sign-out, and the
            # page offered a sign-in to a person signed in.
            # Sign out takes the seal away, and writes its own.
            return self._json({"ok": True, "sealed": True})
        if not signed_in and claudegrant.on(home_for(uid), nid, agent):
            # Said in the log, as the heartbeat's sign-out is: which
            # session's check took a login away is not on the page.
            print(f"[dashboard] {nid} reports {agent} signed out for {uid}, "
                  f"from a check in {proj or 'no space'}", flush=True)
        program = req.get("program") if req.get("program") in ("yes", "no") else ""
        kept_at = req.get("kept_at") if isinstance(req.get("kept_at"), int) else 0
        if program == "no" and signed_in:
            print(f"[dashboard] {nid}: {agent}'s own program refuses the sign-in kept for {uid}, "
                  f"asked in {proj or 'no space'}", flush=True)
        r = claudegrant.report(home_for(uid), nid, req.get("email") or "", req.get("plan") or "",
                               signed_in=signed_in, agent=agent, program=program, kept_at=kept_at)
        return self._result(r)

    def _tty_grant(self, req):
        """Whose terminal a node's bb-tty is about to start, answered here.

        On this container /termws is the one way in, so the account
        _scoped_arg stamps is the account that proved itself. On a node,
        bb-session tty and bb-tty can be started by any process on the
        machine with whatever words it likes, which bb-tty would have
        believed. So on a node bb-tty asks this, with
        the token that rode in on the URL, and takes the account, its name
        and whether it is the owner from the answer and never from the URL.

        The token is the proof. It is signed with a key only this container
        holds, names one project and one account, and expires; the proxy
        mints a fresh one for every terminal it relays. What is asked of it
        is what the proxy asked before relaying: the project the terminal is
        for is the token's, the account is still there and may open it
        (_term_refused, _claude_held), and a writable terminal is for an
        account with a shell, since the proxy sends everybody else to the
        read-only twin. A session holding its own token can therefore open
        what its own account could open through the proxy, and nothing else.
        """
        who = self._who() or {}
        if not who.get("session") or not users.seat_of(who):
            return self._json({"error": "a terminal on a node is granted to a session token "
                                        "minted for an account, and this is not one"}, 403)
        me = users.account_of(who)
        if me is who or not me.get("uid"):
            return self._json({"error": "the account this token was minted for is gone"}, 403)
        arg = str(req.get("arg") or "")
        if _ARG_OWNER.match(arg):
            return self._json({"error": "the argument names its account, which is this "
                                        "answer's to say"}, 400)
        project = _arg_project(arg)
        if not project or project != who["session"]:
            return self._json({"error": f"this token is for {who['session']}, and the terminal "
                                        f"asked for is {'for ' + project if project else refusals.NO_SPACE}"},
                              403)
        rest = "/?arg=" + urllib.parse.quote(arg, safe="")
        refused = self._term_refused(rest, me) or self._claude_held(rest, me)
        if refused:
            return self._json({"error": refused}, 403)
        # A log runs nothing anybody types into: reading it
        # wants the log's own grant, decided above, not a shell.
        if not req.get("ro") and not arg.startswith("log:") and self._term_ro(me, arg):
            return self._json({"error": f"{me['name']} has no shell, so this terminal is the "
                                        "read-only one"}, 403)
        # A coding agent's session on a repository of a project of several
        # works in every repository of it: the others, each
        # with a token of its own for the account, so bb in that tree
        # answers for that repository as it would in a session of its own.
        works, tokens = [], {}
        if agents.of_arg(arg)[0] is not None and repos.project_of(project):
            works = [m for m in repos.members(repos.project_of(project)) if m != project and (WORKSPACE / m).is_dir()]
            tokens = {m: users.mint_session(m, uid=me["uid"]) for m in works}
        # ...and the projects this one reads, for the view bb-session builds
        # (their trees read-only) and the walls bb-tty gives Claude; and the
        # places on its node it is shown, which the view otherwise leaves out.
        return self._json({"uid": me["uid"], "name": me["name"], "project": project,
                           "owner": me.get("role") == "owner",
                           "works": works, "tokens": tokens,
                           "reads": [r for r in prefs.reads_trees(project) if (WORKSPACE / r).is_dir() and r not in works],
                           "sees": (prefs.get(project) or {}).get("sees") or [],
                           # The repository its CI logs are filed under, from
                           # this side's tree, which the view binds that
                           # folder by.
                           "repo": projects.ci_repo_name(project),
                           # Whether it may compute on its node's NVIDIA card:
                           # "on", or who said no, the node or the
                           # project, which aerie gpu then says to the session.
                           "gpu": gpu_for(project, _arg_node(arg)),
                           # Whether its Gradle builds on the node's disk.
                           "build_local": (prefs.get(project) or {}).get("build_local", True),
                           # Which node this terminal is on, by id: what a
                           # session there names when it reports its Claude
                           # sign-in, since a project may work on several.
                           "node": _arg_node(arg) or (prefs.get(project) or {}).get("node") or "",
                           # The container a ctr: terminal goes into, checked
                           # above against its instance's running ones: what
                           # bb-tty execs into, never the URL's word for it.
                           "ctr": (_ARG_CTR.match(arg).group(3) if _ARG_CTR.match(arg)
                                   else _ARG_LOGCTR.match(arg).group(3) if _ARG_LOGCTR.match(arg) else ""),
                           # ...and the VM a vm: console opens: its libvirt
                           # name from the record, never the URL's word for it.
                           "vm": (vm_target(*_ARG_VM.match(arg).groups()).get("domain", "")
                                  if _ARG_VM.match(arg) else "")})

    def _hook(self, req):
        """What a session's hooks have to say, from a NODE (roadmap #24):
        hooks.py says what each kind means. The account is the token's,
        never the request's: a session token minted for a node-bound
        terminal names its account, and that is who the note is filed under
        and who the feed says asked."""
        me = self._who()
        if not me:
            return self._json({"error": "not signed in"}, 401)
        uid = users.seat_of(me)
        project = me.get("session") or ""
        if not uid or not project:
            return self._json({"error": "a hook posts with a session token minted for an "
                                        "account, the one a node-bound terminal carries"}, 403)
        return self._json(*hooks.verb(field(req, "kind"), req, me, uid, project))

    def _bb_relay(self, req):
        """A bb verb from a session on a NODE, run here (roadmap #24). The
        door: a signed-in caller, and the account's `aerie` right on the
        project. Which words travel, whose project a token names and what a
        session may push are bbrelay.py's."""
        me = self._who()
        if not me:
            return self._json({"error": "not signed in"}, 401)
        project, no = bbrelay.admit(me, req)
        if no:
            return self._json(*no)
        if self._refused("bb", project):
            return None
        # A session's aerie bug add, aerie rules add or aerie settings set is its own
        # write like one through the notebook's routes, and was told to it
        # on its next prompt as somebody else's: what moved across
        # the verb is marked seen for the session that ran it.
        before = _seen_now(project, me) if me.get("session") else None
        out = bbrelay.run(me, req, project)
        # What a relayed verb changed in the controller's copy reaches the
        # project's synced nodes now, and the session's bb waits for its own
        # copy to reach this revision before it goes on (syncwait.py).
        argv = req.get("argv") if isinstance(req.get("argv"), list) else []
        if bbrelay.moves_the_tree(argv) and out[1] == 200 and isinstance(out[0], dict) \
                and _sync_bound(project):
            wssync.changed(project)
            out = (out[0] | {"sync_rev": wssync.rev_of(project)}, out[1])
        if before is not None:
            session_mark_own(project, users.seat_of(me), me, since=before)
        return self._json(*out)

    def _agent(self):
        """The node agent's door (docs/nodes.md §4): channel.py says what each
        verb means. What stays here is the HTTP: the node's token from the
        Authorization header, a file streamed, a body read, and the
        long-poll's empty answer."""
        if NODES_DOWN:
            return self._nodes_down()
        verb = self.path.split("?")[0][len("/api/v1/agent/"):]
        hdr = self.headers.get("Authorization", "")
        bearer = hdr[7:] if hdr.startswith("Bearer ") else ""
        # Moved: every node is told where, and knocks there;
        # a node that never heard the move while it was armed is handed its
        # own challenge here, so it knocks too.
        if move.moved_to():
            late = nodes.authenticate(bearer) if bearer else {}
            return self._json(move.moved_answer(late.get("node") or "", tls.key_pin()), 410)
        auth = nodes.authenticate(bearer) if bearer else {"error": "no token"}
        q = self._q()
        # A hosting-only node (nodes.host_only) is held to what running the
        # containers sent to it needs, before any verb is read: nothing of
        # it comes back otherwise, and asking is audited.
        if auth.get("kind") == "node":
            why = nodes.host_refuses(auth["node"], verb, q.get("what", [""])[0] if verb == "download" else "")
            if why:
                # Audited once an hour a node and verb, so a verb asked on a
                # loop does not fill the log.
                said = nodes.host_refused_audit(auth["node"], verb, time.monotonic())
                if said:
                    db.audit(f"node:{auth['node']}", "host-refused", said, {})
                return self._json({"error": why}, 403)
            if nodes.host_only(auth["node"]):
                # A public box's request that stalls is let go rather than
                # holding a thread, and its hellos are counted.
                self.connection.settimeout(120)
                if verb == "hello" and not nodes.host_hello_allowed(auth["node"], time.monotonic()):
                    return self._json({"error": "too many hellos: one in a while is enough"}, 429)
        # The verbs that serve or take a FILE, on any method: channel.py's
        # FILES and PUTS, and download, which is in neither table because a
        # machine not enrolled yet may have the agent and its provisioner.
        if verb in channel.FILES or verb == "download":
            got, status = channel.fetch(verb, auth, q, authed=self._authed)
            if status != 200:
                return self._json(got, status)
            return self._send_file(got)
        if verb in channel.PUTS:
            return self._json(*channel.PUTS[verb](auth, q, self.rfile, self._content_length(bad=0)))
        if self.command != "POST":
            return self._json({"error": "POST"}, 405)
        req = self._read_json()
        if req is None:
            return None
        if auth.get("error"):
            # A hello naming its node, with a token nobody here issued: the
            # row says it is turned away, when it is quiet anyway.
            if verb == "hello" and auth["error"] == "unknown token":
                nodes.refused_unknown(req.get("node"))
            # ...and a node taken back by a token from before its newest,
            # as a restored record holds.
            if verb == "recover" and auth["error"] == "unknown token":
                got = nodes.recover_token(req.get("node"), req.get("tokens"),
                                          peer=self.client_address[0] if self.client_address else "")
                if got:
                    db.audit(f"node:{req.get('node')}", "node-recovered", "", {})
                    return self._json({"ok": True, "token": got})
            return self._json({"error": auth["error"]}, 401)
        # Where the node is, as seen from here: informational on the row,
        # and the address docker-over-ssh, a route's host and the router's
        # peers go to (nodes._addr). The socket's, or what a proxy this
        # install trusts passes on (_peer: its own tunnel, a proxy named in
        # Settings); a node's own X-Forwarded-For named any address it liked.
        addr = self._peer()
        if verb == "work":
            got = channel.work(auth, req, addr, alive=lambda: not tls.client_gone(self.connection))
            if got is None:
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
            return self._json(*got)
        if verb == "sync":
            # Which of its actions and for which tree, beside the request in
            # the trace: a node asking twice a second read as one line that
            # named neither.
            self.trace_extra = sync_trace(req)
        return self._json(*channel.verb(verb, auth, req, addr))

    def _device(self):
        """A person's device's door (devices.py says what each verb
        means): its token from the Authorization header, or for sign-in the
        person's name and password once, which mints that token. What stays
        here is the HTTP, as for the agent's door."""
        if NODES_DOWN:
            return self._nodes_down()
        verb = self.path.split("?")[0][len("/api/v1/device/"):]
        if self._feature_off(self.command, "/api/v1/device/" + verb):
            return None
        # An app from before a break in the door is told so, whatever it
        # asked.
        if (why := devices.door_refused(self.headers.get("X-BB-Door"), self.headers.get("X-BB-App"))):
            return self._json({"error": why, "update": True}, 426)
        if verb == "signin":
            if self.command != "POST":
                return self._json({"error": "POST"}, 405)
            req = self._read_json()
            if req is None:
                return None
            u = users.authenticate(str(req.get("username") or ""), str(req.get("password") or ""), where=self._peer())
            if not u:
                # As the sign-in page: a beat of delay, and not saying which half.
                time.sleep(0.5)
                return self._json({"error": "wrong username or password"}, 401)
            if kept_out(u):
                return self._json({"error": MAINTENANCE_SAID, "maintenance": True}, 503)
            # A role that requires a second factor the account has not set
            # up: the dashboard holds such an account to its setup page, and
            # a device is given no token to go round it with (one was
            # minted and kept at every try, for an app whose first read was
            # then refused).
            if (why := self._device_owes(u)):
                return self._json({"error": why, "two_factor_setup": True}, 403)
            # An app is signed in past the second factor too: a code
            # from the authenticator or a recovery code beside the password.
            if mfa.enabled(u["uid"]):
                keys = self._mfa_keys(u)
                if (left := mfa.held(*keys)):
                    return self._json({"error": f"too many wrong codes: try again in {max(1, left // 60)} minutes"}, 429)
                code = str(req.get("code") or "").strip()
                if not code:
                    return self._json({"error": "this account has two-factor sign-in: add the code your "
                                                "authenticator app shows, or a recovery code", "second_factor": True}, 401)
                if not (mfa.totp_check(u["uid"], code) or mfa.recovery_use(u["uid"], code)):
                    time.sleep(0.5 + mfa.missed(*keys))
                    db.audit(f"user:{u['name']}", "2fa-wrong", u["name"], {"addr": self.client_address[0], "app": True})
                    return self._json({"error": "that code is not right", "second_factor": True}, 401)
                mfa.cleared(keys[0])
                db.audit(f"user:{u['name']}", "2fa-signin", u["name"], {"app": True})
            row, got = devices.mint_for(u, req.get("name"), str(req.get("kind") or "pc"))
            if not row:
                return self._json(got, 400)
            users.touch(u["name"])
            return self._json({**got, "device": row, "account": u["name"]})
        hdr = self.headers.get("Authorization", "")
        auth = devices.authenticate(hdr[7:]) if hdr.startswith("Bearer ") else {"error": "no token"}
        # A phone or a PC signed in as somebody else waits out maintenance
        # mode.
        if not auth.get("error") and kept_out(auth.get("account")):
            return self._json({"error": MAINTENANCE_SAID, "maintenance": True}, 503)
        if self.command != "POST":
            return self._json({"error": "POST"}, 405)
        # A device signed in before its person's role came to require a
        # second factor is held as the dashboard holds them, until it is
        # set up: it may still sign itself out.
        if not auth.get("error") and verb != "signout" and (why := self._device_owes(auth.get("account"))):
            return self._json({"error": why, "two_factor_setup": True}, 403)
        req = self._read_json()
        if req is None:
            return None
        if verb == "web":
            # The phone app's terminal is the dashboard's page in a WebView,
            # which signs in with the cookie a browser gets: minted
            # here for the phone's person from its token, as the password
            # did at /login, and bound to the WebView's User-Agent the app
            # names, the browser that will carry it.
            if auth.get("error"):
                return self._json({"error": auth["error"]}, 401)
            u = users.get((auth.get("account") or {}).get("name") or "") if auth.get("kind") == "phone" else None
            if not u:
                return self._json({"error": "a phone's sign-in opens its terminal, and nothing else's"}, 403)
            lid = logins.mint(u.get("uid") or "", "", str(req.get("ua") or "")[:400], self._client_ip())
            return self._json({"cookie": make_token(u, lid)})
        return self._json(*devices.verb(verb, auth, req))

    def _send_file(self, got):
        """A file the agent fetches, from a path or from bytes, never cached:
        channel.fetch's answer."""
        self.send_response(200)
        self.send_header("Content-Type", got["ctype"])
        self.send_header("Cache-Control", "no-store")
        for k, v in got["headers"].items():
            self.send_header(k, v)
        if "stream" in got:
            # Written as it is made, with no length said, so ended by
            # closing the connection (a synced project's first copy).
            self.end_headers()
            got["stream"](self.wfile)
        elif "path" in got:
            size = got["path"].stat().st_size
            self.send_header("Content-Length", str(size))
            self.end_headers()
            # Exactly what was promised: a transcript may grow while it is
            # sent, and bytes past the length would be the next
            # response's to a client that reuses nothing but reads them. A
            # file that shrank sends fewer, and ends the connection with
            # them, which kept would leave the client waiting for the rest.
            kept, self.close_connection = self.close_connection, True
            with open(got["path"], "rb") as f:
                while size > 0:
                    chunk = f.read(min(1 << 20, size))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    size -= len(chunk)
            if size == 0:
                self.close_connection = kept
        else:
            self.send_header("Content-Length", str(len(got["body"])))
            self.end_headers()
            self.wfile.write(got["body"])
        return None

    def _signin_agent(self, req):
        """The coding agent a sign-in or a sign-out is for:
        Claude when none is named, and only one with a sign-in of its own."""
        a = agents.get(field(req, "agent")) if field(req, "agent") else agents.default()
        return a if a and a.signs_in else None

    def _signin_node(self, req):
        """(node id, refusal) for a sign-in or a sign-out: a person's, never
        a session's, on a node this account may look at, which for an
        account that does not administer is one its own projects work on."""
        me = self._who() or {}
        if me.get("session"):
            return "", ({"error": "a session does not sign an account in or out"}, 403)
        if not self._signin_agent(req):
            return "", ({"error": "no such coding agent, or one with no sign-in of its own"}, 400)
        nid = field(req, "node")
        if not nid:
            return "", ({"error": "which node? A sign-in is made on one node, "
                                  "from its row on the Installed page"}, 400)
        nid, why = self._node_asked(nid)
        if why:
            return "", ({"error": why}, 403)
        return nid, None

    def _signin(self, req):
        """Start a sign-in on one node, or stop the one that is running:
        signin.verb. Another account's flow is not this one's to replace or
        stop (the review of 26 Sep)."""
        me = self._who() or {}
        uid = users.uid_of(me)
        if field(req, "action") == "cancel":
            return self._json(*signin.verb("cancel", "", uid))
        nid, no = self._signin_node(req)
        if no:
            return self._json(*no)
        return self._json(*signin.verb("", nid, uid, self._signin_agent(req).id))

    def _login_code(self, req):
        """Hand the code from the browser to the sign-in flow: signin.take_code,
        for the person whose flow it is."""
        me = self._who() or {}
        uid = users.uid_of(me)
        if not uid or not signin.running(uid):
            return self._json({"error": "no sign-in of yours is running"}, 403)
        return self._json(*signin.take_code(field(req, "code"), uid))

    def _signout(self, req):
        """Sign this account out of a coding agent on one node
        (signin.sign_out): the login is that machine's, so that machine lets
        go of it."""
        nid, no = self._signin_node(req)
        if no:
            return self._json(*no)
        agent = self._signin_agent(req)
        # Not while a conversation of THIS account's is running there.
        # Signing out pulls the ground from under the sessions it started,
        # and a page that has not polled for fifteen seconds can offer a
        # button the answer has moved past, so the refusal is here as well
        # as on the button. Theirs, and on this node: one person signing out
        # does nothing to somebody else's conversation, or to their own on
        # another machine.
        me = users.uid_of(self._who())
        busy = sorted(x["name"] for x in node_tmux_sessions()
                      if x.get("node_id") == nid
                      and agents.of_session(tmux_base(x["name"]))[0] is agent
                      and (tmux_owner(x["name"]) or users.uid_of(
                          users.get(users.owner_name() or ""))) == me)
        if busy:
            # Said as projects, not tmux names: "u_3deb3420~claude-hello"
            # named nothing a person recognizes, and every one listed is
            # the asker's own.
            projs = sorted({agents.of_session(tmux_base(n))[1] for n in busy})
            return self._json({"error": f"end your {agent.name} session"
                               + ("s" if len(projs) > 1 else "") + " on "
                               + ", ".join(projs) + " first (Sessions, or the tab's Close)"}, 409)
        payload, status = signin.sign_out(nid, me, agent.id)
        if status == 200:
            # The row says so at once; the node's own report, which the job
            # prompts, is what keeps it true.
            claudegrant.report(home_for(me), nid, "", signed_in=False, agent=agent.id)
        return self._json(payload, status)

    def _roadmap(self, req):
        """Add, send, edit or drop one item on a project's list: roadmap.verb
        says what each action means.

        The project is checked against the real list for the same reason every
        other endpoint here does it: a name that came back off the filesystem
        cannot name something that was never there.
        """
        # One door for the notebook's routes (_notebook_write): the reads
        # are named, so an action added later is a write until somebody says
        # otherwise.
        if not (name := self._notebook_write(req, reads=("history", "finished"))):
            return
        act = field(req, "action")
        # "send" is a write to the roadmap (it marks a step sent) and starts a
        # session's turn, so it goes with the rest; the lock is _readonly's,
        # asked above for every write and never for the two reads.
        # Closing a batch its session will never close is an
        # administrator's, like the other decisions about other people's work.
        if act == "batch-close" and self._refused("settings", name):
            return
        return self._json(*roadmap.verb(name, act, req, self._who() or {}, live=sessions_anywhere(),
                                        prefix=users.tmux_prefix(self._who())))

    def _phone_payload(self, node="", probe=False):
        """The Phone page's data as this request reads it: who is asking, the
        nodes they may see (_node_scope) and this browser's own address and
        kind, which phone.tab_view decides whether to offer."""
        return phone.tab_view(users.whose(self._who()), admin=users.is_admin(self._who()),
                              project=(self._who() or {}).get("session") or "",
                              node=node, probe=probe, scope=self._node_scope(),
                              ua=self.headers.get("User-Agent", ""),
                              addr=self.client_address[0] if self.client_address else "",
                              who=self._who())

    def _reads(self, project):
        """Whether this session may read `project`: one its project reads
        (prefs.reads), the same answer the notebook's reads get."""
        me = self._who() or {}
        return bool(me.get("session")) and project in (me.get("reads") or []) \
            and not users.may(me, "read", project)

    def _docker_ctl(self, req):
        """Start, stop, restart or read the log of ONE container on a node.

        Any container on that daemon, which is the point: the operator asked
        for a manager rather than a list of what AerieOS made, and what
        makes that acceptable is the same thing that makes the rest of this
        acceptable, namely that the daemon belongs to a machine whose only job
        is running containers.

        An administrator's, like every other docker write here, and the log
        with them: a container's log is whatever it decided to print, which
        on somebody else's container is not a thing to hand out by role.

        The one exception is a SESSION, on a container that belongs to its
        project: containers.session_verb says what it
        may do with one.
        """
        me = self._who() or {}
        sess = me.get("session") or ""
        act, name = field(req, "action"), field(req, "container")
        if sess:
            # The log of a container that belongs to a project this session
            # reads is a read; everything else is its own project's.
            proj = field(req, "project")
            if act == "logs" and proj and proj != sess and self._reads(proj):
                return self._json(*containers.session_verb(proj, me, act, name, req, read_only=True))
            if self._session_held("docker-read" if act == "logs" else "docker-write", sess):
                return None
            return self._json(*containers.session_verb(sess, me, act, name, req))
        nid, why = self._node_asked(field(req, "node"))
        if why:
            return self._json({"error": why}, 400)
        # Which project it belongs to: one of them, or none.
        under = field(req, "owner")
        if act == "owner" and under and under not in set(project_names(me)):
            return self._json({"error": f"no space called {under}"}, 400)
        # Onto the LAN opens a way out of the wall around a project's
        # containers: an administrator's, as the node's own switches are.
        if act in containers.LAN_CTL and not users.is_admin(me):
            return self._json({"error": "letting a container reach the network around its node is an administrator's"}, 403)
        # A project's container is worked on by the people on that project,
        # an administrator as much as anyone: one not on it adds it to
        # their own list first. System's and nobody's stay an administrator's.
        # The owner's check and the act read the daemon's list once between
        # them (devapp.one_listing): Start on boot read it twice first.
        # Each asks what the container is (Containers
        # Write on any space started, stopped and pruned every container on a
        # node): a prune reaches the node's whole store, Nodes Write on it; a
        # System container is a service, Configure on its node; a space's,
        # Containers Write on that space; one of no space, Containers Write
        # Everywhere. Moving one to a space asks the same of that space.
        with devapp.one_listing():
            if act == "prune":
                if self._refused_on_node("nodes-write", nid):
                    return
                return self._json(*containers.admin_verb(act, name, nid, under))
            with devapp.on_node(nid or None):
                owner = containers.owner_named(name)
            # The seatbelt's own sentence first (a space not taken on, and
            # how to take it on), then what the account's roles say.
            if act == "logs" and (why := self._ctr_may(me, "docker-read", owner, nid or "")):
                return self._json({"error": why}, 403)
            if why := self._not_on_list(me, owner):
                return self._json({"error": why}, 403)
            if act != "logs" and (self._refused_on_node("configure", nid) if owner == devapp.SYSTEM
                                  else self._refused("docker-write", owner) if owner and registry.is_project(owner)
                                  else self._refused("docker-any")):
                return
            if act == "owner" and under and self._refused("docker-write", under):
                return
            return self._json(*containers.admin_verb(act, name, nid, under))

    def _devapp_refused(self, me, name, act, req):
        """True, with the 403 written, when a person may not do `act` to the
        instance or written container `name` names, asked of the space it
        belongs to (the write gate named no space,
        so Containers Write on one space changed another's): Containers Read
        there to read its state, Containers Write to change it, and a rebuild,
        an abort or a test either that or Spaces Write, whose sentence is
        builds and tests; one of AerieOS's own, Configure on the node it is on
        (on every node for one being made, or on no node yet); one of no
        space, Containers Write Everywhere to change it."""
        on = ""
        if act == "new":
            own = field(req, "owner") or (name if registry.is_project(name) else "")
        else:
            inst = field(req, "instance") or devapp.only_instance(name)
            own = devapp.owner_of(name, inst)
            on = devapp.instance_node(name, inst) or "" if own == devapp.SYSTEM else ""
        reading = act in ("starter", "state", "probe")
        if own == devapp.SYSTEM:
            return not reading and self._refused_on_node("configure", on)
        if own and registry.is_project(own):
            if reading:
                return self._refused("docker-read", own)
            if act in ("rebuild", "abort", "test") and not users.may(me, "work", own):
                return False
            return self._refused("docker-write", own)
        return not reading and self._refused("docker-any")

    def _not_on_list(self, me, owner):
        """Why `me` may not act on a container of project `owner`, or "":
        the project list's seatbelt (users.may_work), which an administrator
        wears too. A container of no project, of System, or of a
        project gone to the trash asks nothing of it."""
        if not owner or owner == devapp.SYSTEM or not registry.is_project(owner) or users.may_work(me, owner):
            return ""
        return (f"{registry.label(owner)} is not on your list of spaces: "
                "add it to your own list on the Users page to work on its containers")

    def _container(self, req):
        """A container from a compose file written here, with no project:
        containers.tab_verb.

        Its own endpoint rather than an action on _devapp, because _devapp
        starts by insisting the caller names a project and this one has none:
        that is the whole of what it is.

        An administrator's, like every other write here that is configuration
        rather than a run of the code. It was the page alone that knew that
        (mayDocker hides the buttons), and a hidden button is not a refusal:
        writing a compose file and building from it is root-shaped power on
        the node, so the endpoint says no itself.
        """
        # Asked of what the container is (Containers
        # Write on any space read and wrote every written container, its
        # environment's secrets among it): a space's, on that space; one of
        # AerieOS's own, Configure on the node it is on (on every node for
        # one being made, which has none yet); one for no space, Containers
        # Write held Everywhere.
        act, name = field(req, "action"), field(req, "name")
        owner = field(req, "owner") if act == "create" else devapp.owner_of(name, devapp.MAIN) if name else ""
        on = devapp.instance_node(name, devapp.MAIN) or "" if owner == devapp.SYSTEM and name and act != "create" else ""
        if (self._refused_on_node("configure", on) if owner == devapp.SYSTEM
                else self._refused("docker-write", owner) if owner and registry.is_project(owner)
                else self._refused("docker-any")):
            return
        # A new one's name against every space's, the ones this account does
        # not see among them: the store keys a space and a written container
        # alike, so a name that is a hidden space's would take that space's
        # place in it. Said as taken and no more, where tab_verb names a
        # space the account sees.
        if act == "create" and devapp._slug(name):
            mine = set(project_names(self._who()))
            if any(devapp._slug(p) == devapp._slug(name) for p in project_names(users.ALL) if p not in mine):
                return self._json({"error": f"{devapp._slug(name)} is taken: a container written here needs a name of its own"}, 400)
        return self._json(*containers.tab_verb(act, name, req, seen=lambda: project_names(self._who())))

    def _logs(self, req):
        """The log policy, and the two things that can be done to the pile:
        logs.verb. An administrator's."""
        if self._refused("controller"):
            return
        return self._json(*logs.verb(field(req, "action"), req))

    def _idle(self, req):
        """The idle rule for every agent's sessions (idle.py): minutes, 0 for never.
        Operator-only, like the log policy beside it."""
        if self._refused("controller"):
            return
        r = idle.set_minutes(req.get("minutes"))
        return self._result(r)

    def _paths(self, req):
        """Where the controller keeps one kind of what grows (paths.py), and
        what is there moved across. An administrator's, never a session's:
        it is this machine's disks."""
        if self._refused("controller"):
            return
        name = field(req, "name")
        r = paths.set_path(name, field(req, "path"))
        if r.get("ok"):
            db.audit(self._principal(), "paths", name, {"path": field(req, "path"), "moving": r.get("moving")})
        return self._result(r)

    def _devapp(self, req):
        """The dev-instance controls: the Containers page's buttons, and `aerie devapp`
        from a session. Who may press which is the gates below, each a
        method asked in this order (what the request names, whose it is, what
        the asker may do to it, where it would land, a session's own node and
        dial, a locked space, the spaces it names); then the one call, where
        which verb means what is devactions.py's to say."""
        me = self._who() or {}
        sess = me.get("session") or ""
        if not (named := self._devapp_named(req, me)):
            return None
        name, act = named
        if self._devapp_whose(me, sess, name, act, req) or self._devapp_may(me, sess, name, act, req) \
                or self._devapp_lands(me, sess, name, act, req) or self._devapp_session(me, sess, name, act, req) \
                or self._devapp_locked(me, sess, name, act, req) or self._devapp_targets(me, sess, name, act, req):
            return None
        # Which instance of that project. Absent means the one every project
        # has always had, so a caller that predates instances still works and
        # a request that names a strange one is answered rather than obeyed:
        # the name decides a compose project and a data directory, and those
        # are not places to let an arbitrary string reach.
        # A request naming no instance means the project's only one, when
        # it has exactly one: a space's own may be called myapp-dev, and
        # aerie devapp from a session was answering for a `main` that did not
        # exist (15 Sep). With several, `main`; bb takes --instance for that.
        # A NEW one named by nobody takes the name Send would offer: the
        # project's own while it has none, then one beside it.
        inst = field(req, "instance") or (devapp.send_name(name, field(req, "compose")) if act == "new"
                                          else devapp.only_instance(name))
        # A session at `ask` puts the change in front of a person instead;
        # devactions.request says which changes those are.
        return self._json(*devactions.request(
            name, inst, act, req, me=me, principal=self._principal(),
            dial=prefs.get(sess)["devbuild"] if sess else "",
            # The command is the project's own, from its settings.
            test_cmd=prefs.get(name)["test"] if act == "test" else ""))

    def _devapp_named(self, req, me):
        """(the space or written container a dev-instance request names, its
        action), with a container's own name read into the request's space
        and instance; None, with the refusal written, where it names
        neither."""
        # Named as the Docker tab lists it, for one that is not the caller's
        # own project's: a container written here, or another project's
        # instance that belongs to this one (aerie devapp --container NAME).
        ctr = field(req, "container")
        if ctr:
            row = devapp.row_named(ctr)
            if not row:
                self._json({"error": f"no container called {ctr} on record here"}, 400)
                return None
            req["project"], req["instance"] = row
        name = field(req, "project")
        # A project, OR a container written here, which is not a project and
        # never will be, but carries every one of these controls. Checked
        # against the store rather than waved through: this name reaches a
        # compose call and a data directory either way.
        if name not in set(project_names(me)) \
                and name not in containers.overview_names():
            self._json({"error": f"not a space or container: {name}"}, 400)
            return None
        act = field(req, "action")
        # The verb onto this request's trace row: a POST keyed by its
        # path alone could not say which devapp action was the slow one.
        self.trace_extra = f"action={act}" if isinstance(act, str) and act.replace("-", "").isalnum() else ""
        return name, act

    def _devapp_whose(self, me, sess, name, act, req):
        """True, with the 403 written, where what the request names is not
        the asker's to reach."""
        # WHOSE IT IS, before anything else is asked: an account that is not
        # an administrator reaches what belongs to its projects, and a
        # session what belongs to its own one. The
        # same answer a stranger's container gets, whatever the verb, so a
        # session cannot learn by asking what another project runs.
        if not users.is_admin(me):
            want = field(req, "instance") or (devapp.send_name(name, field(req, "compose")) if act == "new"
                                              else devapp.only_instance(name))
            owner = devapp.owner_of(name, want)
            # ...and a session reads what belongs to a project its own reads:
            # the state and the starter env, never a change.
            reads = {owner} if sess and act in ("state", "starter", "probe") and owner and self._reads(owner) else set()
            if owner not in ({sess} | reads if sess else set(project_names(me))):
                self._json({"error": containers.not_ours(devapp.pname(name, want), sess)}, 403)
                return True
        # ...and an administrator sees every project's and changes those on
        # their own list; reading one is everybody's.
        elif act not in ("starter", "state", "probe"):
            want = field(req, "instance") or (devapp.send_name(name, field(req, "compose")) if act == "new"
                                              else devapp.only_instance(name))
            if why := self._not_on_list(me, devapp.owner_of(name, want)):
                self._json({"error": why}, 403)
                return True
        return False

    def _devapp_may(self, me, sess, name, act, req):
        """True, with the 403 written, where the asker may not do this
        action: a session's by the action and what its account holds, a
        person's by _devapp_refused."""
        # Reading is everybody's; changing what is running is not (roadmap
        # #27). Named, not derived from the verb: an action that should be
        # restricted and is not on this list is a decision somebody has to
        # make, which is the same rule MACROS follows.
        #
        #   probe: a read too, whether the instance answers on its
        #     node's loopback, from its own published ports only.
        #   starter, state: reads, returning the project's .env.example and
        #     the row.
        #   rebuild, abort: a user's own work, on purpose. Somebody given a
        #     project has to be able to build what they committed and look at
        #     it, or the project is read-only in the way that matters. Rebuild
        #     is build-then-down-then-up, so it is also how a stopped instance
        #     comes back, and the page already ghosts it until the code has
        #     actually moved. Abort follows it: whoever may start a build may
        #     stop one, or a mistake is somebody else's problem to clear.
        #
        # Everything else (new, remove, env, route) is configuration rather
        # than a run of the code, and stays an administrator's: except, for a
        # SESSION, what its project's dial hands over below (its env, and
        # creating and removing the project's own container), which the dial
        # decides rather than this gate, since a session never passes this one.
        session = bool(sess)
        dialed = ("env-get", "env-set", "new", "remove", "override", "gpu") if session else ()
        if session:
            if act not in ("starter", "state", "probe", "rebuild", "abort", "test") + dialed \
                    and self._refused("docker-write"):
                return True
            # ...and what the dial hands a session, never past its account.
            if act in dialed and self._session_held("docker-write", sess):
                return True
        elif self._devapp_refused(me, name, act, req):
            return True
        # A compose file edited from the Docker tab is a file in the project's
        # tree: a write to the project as well as to its container.
        if act == "compose-set" and self._readonly(name):
            return True
        return False

    def _devapp_lands(self, me, sess, name, act, req):
        """True, with the 403 written, where a container would land under a
        space not on the asker's list or on a node that is not theirs to
        name; a node named by its name becomes its id in the request."""
        session = bool(sess)
        # Sending, copying or moving a container, or putting it under another
        # project, names only projects on the asker's own list, for an
        # administrator and the owner as for a user:
        # they could add any project to their list first, and this is the
        # seatbelt against a container landing under the wrong one.
        if not session and act in ("new", "relocate", "owner", "move"):
            for target in [name if act in ("new", "relocate") else "",
                           field(req, "owner") if act in ("new", "owner") else "",
                           field(req, "to") if act == "move" else ""]:
                # A project, not a container written here: one of those is
                # nobody's list to be on.
                if target and registry.is_project(target) and not users.may_work(me, target):
                    self._json({"error": f"{registry.label(target)} is not on your list of spaces: "
                                         "add it to your own list on the Users page first"}, 403)
                    return True
        if act == "relocate" and session:
            self._json({"error": "copying or moving a container to another node is a person's: "
                                 "it puts the space's data on another machine"}, 403)
            return True
        # A node named by its name (aerie devapp add --node NAME) is its id here.
        if act == "new" and req.get("node") and not NODES_DOWN and not nodes.node(str(req["node"])):
            hit = [n for n in nodes.node_list() if n.get("name") == str(req["node"]) and n.get("state") != "retired"]
            if hit:
                req["node"] = hit[0]["id"]
        if act == "new" and req.get("ship") is True:
            # A session may make one there when its project names the node
            # under Hosts its containers on (prefs.hosts, the operator, 10
            # Oct), under its Run its container dial below; anywhere else it
            # is a person's.
            if session and (name != sess or str(req.get("node") or "") not in (prefs.get(sess).get("hosts") or [])):
                self._json({"error": "sending a space's container to a node it is not on is a "
                                     "person's, unless the node is listed under Also works on in the "
                                     "space's settings (a hosting-only node takes containers alone): "
                                     "it puts the space's image on another machine"}, 403)
                return True
            if not session and self._refused("node", name):
                return True
        return False

    def _devapp_session(self, me, sess, name, act, req):
        """True, with the 403 written, where a session asks about an instance
        that is not on its own node, or its space's Run its container dial
        says deny; a session's new container is held to its own space and
        node in the request."""
        # A SESSION is a further question, and the answer is a per-project
        # dial with the notebook's own three words. Rebuild runs the project's
        # own Dockerfile and brings the container up on the node's daemon: for
        # a project whose loop is "change it, rebuild it, look at it" that is
        # exactly what you want a session doing; `ask` puts the reason in
        # front of a person first; `deny`, the default, keeps the button the
        # operator's. The read verbs are nobody's secret.
        #
        # It governs rebuild, abort, the env and creating the project's own
        # container, and NOTHING else: remove and route are docker-write
        # above, which a session's principal never has. A test run is not on
        # it: it runs the project's own test command inside a container that
        # is already up, which a session could run on the node anyway.
        # ...and before the dial, a session may only touch the instance on its
        # OWN node. A session runs on the project's node; an instance pinned
        # to another one is a container on a machine this session is not on,
        # left behind by a node change and still running on purpose. Using or
        # rebuilding it from here would act on somebody else's box through a
        # row that happens to carry this project's name, and a rebuild would
        # bounce a service still being used. The operator keeps both, through
        # the Docker manager, which is where an instance is removed.
        # The exception is one SENT there on purpose: its image is
        # built on the project's own node and shipped, and the project's
        # sessions are the ones meant to rebuild it.
        session = bool(sess)
        if act not in ("starter", "state", "probe") and session:
            on = devapp.instance_node(name, field(req, "instance"))
            mine = devapp.project_daemon(sess)
            # A shipped one is the session's while its node is still under the
            # project's Hosts its containers on; taken off, the container stays
            # the project's and the session loses it like any other left behind.
            # The repository's own setting, the one the instance belongs to: a
            # space's session works on each of its repositories.
            shipped_there = devapp._read_rec(name, devapp.instance_key(name, field(req, "instance") or devapp.MAIN)).get("ship") \
                and on in ((prefs.get(name).get("hosts") or []) + (prefs.get(sess).get("hosts") or []))
            # ...and one on a node its repository or its space works on or
            # hosts containers on (Also works on, set on the space's door),
            # however it got there: aerie devapp add --node, before the
            # repository joined this space.
            shipped_there = shipped_there or on in [n for w in (name, sess) for n in
                                                     (devapp.nodes_of(w) or []) + (prefs.get(w).get("hosts") or [])]
            if on and mine and on != mine and not shipped_there:
                self._json({"error": "this dev instance is on another node: it stayed "
                                     "where it was running when this space moved, "
                                     "and a session works on its own node's. The "
                                     "operator uses or removes it from the Docker "
                                     "manager"}, 403)
                return True
        if act not in ("starter", "state", "probe", "test") and session:
            # The dial is the project's (Agents may: Run its container, in its
            # settings) and covers rebuilding its containers, changing their
            # env and sending the project to Docker, its own container or
            # another beside it, so
            # a session can bring a container up by request. What a container
            # IS stays out of reach: `new` from a session is the project's own
            # compose file on its own node, never another project's and never
            # a file it wrote, which is `aerie container ask` and an
            # administrator's.
            # The dial of the project it belongs to, which is the session's
            # own: the gate above let nothing else through.
            mode = prefs.get(sess)["devbuild"]
            if mode == "deny":
                self._json({"error": devapp.RUN_DENIED}, 403)
                return True
            if act == "new":
                if "owner" in req and field(req, "owner") != name:
                    self._json({"error": "a session creates its own space's container, "
                                         "belonging to its own space"}, 403)
                    return True
                req.pop("owner", None)
                # ...on its own node: the node a session names is dropped,
                # except for one it ships to, which the hosts gate above has
                # already held to the project's Hosts its containers on.
                # Dropped whole, a shipped new passed that gate and then
                # landed, unshipped, on the project's own node.
                if req.get("ship") is not True:
                    req["node"] = ""
        return False

    def _devapp_locked(self, me, sess, name, act, req):
        """True, with the 403 written, where the space, or the one a written
        container belongs to, is locked against the asker."""
        if act not in ("starter", "state") and name in project_names(me) \
                and self._readonly(name):
            return True
        # ...and for a container written here, the project it belongs to,
        # for anybody but an administrator: a session of a locked project
        # does not work on its containers either.
        if act not in ("starter", "state") and not users.is_admin(me) \
                and name not in set(project_names(me)) \
                and self._readonly(devapp.owner_of(name, field(req, "instance") or devapp.MAIN)):
            return True
        return False

    def _devapp_targets(self, me, sess, name, act, req):
        """True, with the refusal written, where the request names another
        space the asker does not see, or a session asks to move a container
        between spaces."""
        # `new` is the one action whose instance does not exist yet, which is
        # what it is for; the project it is made for is checked here, where
        # the account is known, and everything else is the module's: which
        # verb means what is devactions.py's to say (the one-file rule), and
        # this handler holds the gate. `owner` names a project the same way.
        if act == "new":
            under = field(req, "owner")
            if under and self._not_project(under):
                return True
        # Moving one between projects crosses two of them: a person's, and
        # only into a project they can see.
        if act == "move":
            if me.get("session"):
                self._json({"error": "moving a container to another space is a person's, "
                                     "on the Containers page"}, 403)
                return True
            if field(req, "to") not in set(project_names(me)):
                self._json({"error": f"no space called {field(req, 'to')}"}, 400)
                return True
        if act == "owner" and field(req, "owner") \
                and field(req, "owner") not in set(project_names(me)):
            self._json({"error": f"no space called {field(req, 'owner')}"}, 400)
            return True
        return False

    def _version(self, req):
        """Move a project's version, cut or change a release, read and
        publish its drafts, or change who may: each action is a row of
        VERSION_ACTS (a change to a published release one of RELEASE_CHANGES),
        which says whose it is and what it asks, and this walks the row and
        makes its one call."""
        if not (name := self._project_asked(req)):
            return
        act, who = field(req, "action"), self._who() or {}
        if act in RELEASE_CHANGES:
            return self._release_change(act, name, req, who)
        session, dry = bool(who.get("session")), req.get("dry") is True
        row = VERSION_ACTS.get("release:asked" if act == "release" and (session or dry) else act) or VERSION_ACTS[""]
        if session and row.persons:
            return self._json({"error": row.persons}, 403)
        if self._session_elsewhere(name, row.elsewhere):
            return None
        if not session and row.ask and self._refused(row.ask, name):
            return None
        mode = ""
        if row.dial:
            # A look that makes nothing (dry) is under no dial.
            mode = "dry" if dry else self._dialed(name, row.dial, row.instead)
            if not mode:
                return None
        got, status = row.run(name, act, req, who, self._principal(), mode)
        if row.audit and isinstance(got, dict) and got.get("ok"):
            db.audit(self._principal(), row.audit, name, {"tag": field(req, "tag")})
        return self._json(got, status)

    def _release_change(self, act, name, req, who):
        """One of the changes to a published release (RELEASE_CHANGES). A
        session's is on its own space and no other, under the release's
        dial, and each is its own ask of the owner; a person's is done as it
        is asked, by an account with the version area on the space."""
        ch = RELEASE_CHANGES[act]
        session = who.get("session")
        if self._session_elsewhere(name, f"a session {ch.does} its own space's release and no other"):
            return None
        if not session and self._refused("version", name):
            return None
        tag = field(req, "tag")
        if ch.newest and not tag:
            tag, why = version.current_tag(name, field(req, "component") or "")
            if why:
                return self._json({"error": why}, 400)
        mode = self._dialed(name, "release", ch.instead, person=not session)
        if not mode:
            return None
        plan = ch.plan(name, tag, req)
        if plan.get("error"):
            return self._json(plan, 400)
        acct = users.account_of(who) or {}
        if mode == "auto" and not (session and ch.asks):
            return self._json(*ch.do(name, plan, str(acct.get("name") or ""), self._principal()))
        r = ch.ask(field(req, "why"), name, plan, membership.owner_of(name),
                   membership.owner_name(name) or "the space's owner",
                   asker_name=str(acct.get("name") or ""), principal=self._principal())
        return self._result(r)

    def _members(self, req):
        """A project's owner, whether it is invite only, its people and its
        invitations, and an invitee's answer (membership.verb). A session's
        token does not reach this route (SESSION_ROUTES): who joins a project
        is a person's decision."""
        me = self._who() or {}
        if not me:
            return self._json({"error": "not signed in"}, 401)
        name = field(req, "project")
        # An invitee answers about a project it may not see yet.
        if field(req, "action") not in ("accept", "decline", "withdraw") and self._not_project(name):
            return None
        body, code = membership.verb(me, req)
        if field(req, "action") in ("accept", "decline") and code == 200:
            notices.add(users.uid_of(me), f"You {'accepted' if body.get('joined') else 'declined'} an invitation: {body.get('label') or ''}",
                        kind="ask", go={"to": "space", "id": body["project"]} if body.get("joined") else None)
        return self._json(body, code)

    # The settings' secrets as the Keys page names them.
    KEPT_SETTINGS = {"tunnel_token": ("Cloudflare tunnel token", "the tunnel that serves this controller"),
                     "cf_api_token": ("Cloudflare API token", "the tunnel's hostnames and DNS records")}

    def _keys(self, req):
        """POST /api/keys: the install key and everything kept under
        it for an administrator (status, show, saved, change), and the
        account's own key for its sign-ins on the nodes (mine, change-mine).
        A session's token does not reach this route (SESSION_ROUTES)."""
        who = self._who() or {}
        act = field(req, "action")
        uid = users.uid_of(who) or ""
        if act == "mine":
            # The account's key store as Profile lists it: its key and
            # each forge it linked, with the projects linked to it; never a
            # value, and nothing here hands one out.
            # Each token with the projects linked to it, by their shown names.
            forges = [dict(f, projects=[registry.label(p) for p in gitcreds.linked_projects(uid, f["id"])])
                      for f in accountkeys.forges_of(uid)] if uid else []
            return self._json({**accountkeys.status(uid), "forges": forges})
        if act == "unlink-forge":
            fid = field(req, "id")
            if gitcreds.linked_projects(uid, fid):
                return self._json({"error": "a space uses this token: give it another in its settings first, "
                                            "or purge your key store"}, 409)
            return self._json({"ok": accountkeys.unlink_forge(uid, fid)})
        if act == "purge":
            return self._json(self._keys_purge(uid, who.get("name") or uid))
        if act == "change-mine":
            body, code = accountkeys.change(uid, str(req.get("key") or ""))
            if code == 200:
                print(f"dashboard: {who.get('name') or uid} changed their account key", flush=True)
            return self._json(body, code)
        if act in ("unlock", "lock", "unlock-for", "uses", "own-preview", "own-key", "own-back", "prf-begin"):
            return self._json(*self._store_verb(act, uid, who, req))
        if self._refused("controller"):
            return
        if act == "status":
            return self._json({"install": installkey.status(), "kept": self._keys_kept()})
        if act == "show":
            body, code = installkey.reveal()
            if code == 200:
                print(f"dashboard: {who.get('name')} was shown the install key", flush=True)
            return self._json(body, code)
        if act == "saved":
            return self._json(*installkey.saved(field(req, "fingerprint")))
        if act == "purge-for":
            # An administrator's, for an account that cannot sign in to purge
            # its own.
            acct = users.get(field(req, "account")) or {}
            if not acct.get("uid"):
                return self._json({"error": refusals.NO_ACCOUNT}, 404)
            print(f"dashboard: {who.get('name')} purged {acct.get('name')}'s key store", flush=True)
            return self._json(self._keys_purge(acct["uid"], acct.get("name") or acct["uid"]))
        if act == "change":
            body, code = installkey.change(str(req.get("key") or ""))
            if code == 200:
                print(f"dashboard: {who.get('name')} changed the install key; {body['resealed']} sealed again", flush=True)
            return self._json(body, code)
        return self._json({"error": f"unknown action {act!r}"}, 400)

    def _store_secret(self, uid, req):
        """The person's secret for their own key, from the request: a
        passkey's PRF output, proved by the passkey's own assertion
        (mfa.passkey_check), or the key they keep, typed; (secret, how,
        passkey id) or (None, why, "")."""
        pk = req.get("passkey") if isinstance(req.get("passkey"), dict) else None
        if pk:
            if not mfa.passkey_check(uid, self._origin(), str(pk.get("id") or ""), pk.get("client"), pk.get("auth"), pk.get("sig")):
                return None, "the passkey did not prove itself", ""
            try:
                secret = base64.urlsafe_b64decode(str(pk.get("prf") or "") + "=" * (-len(str(pk.get("prf") or "")) % 4))
            except (ValueError, TypeError):
                secret = b""
            if len(secret) < 16:
                return None, "this passkey gave no secret: it does not do PRF, so it cannot hold a key; add one that does, or keep a key yourself", ""
            return secret, "passkey", str(pk.get("id") or "")
        secret = unlocks.secret_from_hex(req.get("key"))
        if secret:
            return secret, "key", ""
        return None, "a passkey's answer or the key you keep (64 hex characters) opens it", ""

    def _store_verb(self, act, uid, who, req):
        """Profile's Your key store presses: unlock for
        the window picked, lock, the window alone, the uses, and the move
        under a key of the person's own and back."""
        if not uid:
            return {"error": refusals.NO_ACCOUNT}, 404
        name = who.get("name") or uid
        if act == "uses":
            labels = {}
            return {"uses": [{**u, "project": registry.label(u["project"]) if u.get("project") else "",
                              "by": labels.setdefault(u["by"], _name_of_uid(u["by"])) if u.get("by") else ""}
                             for u in unlocks.uses(uid)], **unlocks.status(uid)}, 200
        if act == "lock":
            print(f"dashboard: {name} locked their key store", flush=True)
            return {**unlocks.lock(uid, why="locked"), **unlocks.status(uid)}, 200
        if act == "unlock-for":
            try:
                for_s = int(req.get("for"))
            except (TypeError, ValueError):
                for_s = -1
            if not accountkeys.set_unlock_for(uid, for_s):
                return {"error": "the window is a quarter of an hour, an hour, eight hours, or while signed in"}, 400
            return unlocks.status(uid), 200
        if act == "prf-begin":
            return {"challenge": mfa.challenge(uid, "get"), "ids": mfa.passkey_ids(uid), "salt": unlocks.prf_salt(uid)}, 200
        if act == "unlock":
            for_s = req.get("for") if req.get("for") in unlocks.CHOICES else None
            if unlocks.is_own(uid):
                secret, how, _ = self._store_secret(uid, req)
                if secret is None:
                    return {"error": how}, 400
                got = unlocks.unlock(uid, secret, for_s)
            else:
                got = unlocks.unlock(uid, None, for_s)
            if got.get("error"):
                return got, 400
            db.audit(f"user:{name}", "key store unlocked", uid, {"for": unlocks.unlock_for(uid)})
            return {**got, **unlocks.status(uid)}, 200
        if act == "own-preview":
            # What moving the store under their own key means: each project
            # whose background work runs with a token of theirs.
            rows = []
            for fg in accountkeys.forges_of(uid):
                for p in gitcreds.linked_projects(uid, fg["id"]):
                    rows.append({"project": p, "label": registry.label(p), "host": fg["host"], "login": fg["login"], "id": fg["id"]})
            return {"projects": rows, "passkeys": [k for k in mfa.summary(uid)["passkeys"]], **unlocks.status(uid)}, 200
        if act == "own-key":
            secret, how, pid = self._store_secret(uid, req)
            if secret is None:
                return {"error": how}, 400
            keep = {str(p) for p in (req.get("keep") or []) if isinstance(p, str)}
            # The tokens a project's background work runs with go to the
            # controller's store as that project's own, unless kept.
            moved = []
            for fg in accountkeys.forges_of(uid):
                for p in gitcreds.linked_projects(uid, fg["id"]):
                    if p in keep:
                        continue
                    line = accountkeys.forge_line(uid, fg["id"], why="moved to the space", project=p, by=uid)
                    if line and gitcreds.keep_as_own(p, line):
                        moved.append(p)
            body, code = accountkeys.move_to_own(uid, secret, how, pid)
            if code == 200:
                body["moved"] = moved
                db.audit(f"user:{name}", "key store under own key", uid, {"how": how, "moved": len(moved)})
                print(f"dashboard: {name} moved their key store under a key of their own ({how})", flush=True)
            return body, code
        if act == "own-back":
            body, code = accountkeys.move_back(uid)
            if code == 200:
                db.audit(f"user:{name}", "key store under the install key", uid, {})
            return body, code
        return {"error": f"unknown action {act!r}"}, 400

    def _keys_purge(self, uid, name):
        """An account's key store emptied: its key and what it linked
        gone, and the projects linked to it unlinked; its sign-ins on the
        nodes open no more, and a new key is made the next time one is
        sealed."""
        unlinked = gitcreds.unlink_account(uid, name) if uid else []
        accountkeys.forget(uid)
        print(f"dashboard: {name}'s key store purged; {len(unlinked)} project(s) unlinked", flush=True)
        return {"ok": True, "unlinked": unlinked}

    def _keys_kept(self):
        """What the install keeps under its key, by kind, each row naming
        what uses it and where it is changed; no value, sealed or not."""
        rows = []
        names = {u.get("uid"): u.get("name") for u in users.all_users() if u.get("uid")}
        # Where the bell reaches each person: a destination's token
        # or address, sealed, used by nothing but the send.
        for r in reach.at_rest():
            rows.append({"kind": "reach", "name": f"{names.get(r['uid'], r['uid'])}: {r['name']}",
                         "uses": "the bell sent there", "sealed": r["sealed"], "go": ["profile", ""]})
        # A node's model router: the provider keys and its master key.
        for r in router.at_rest():
            rows.append({"kind": "router", "name": f"{(nodes.node(r['node']) or {}).get('name') or r['node']}: {r['name']}",
                         "uses": "the model router there", "sealed": r["sealed"], "go": ["nodes", r["node"]]})
        for f in sorted((STATE / "gitcreds").iterdir()) if (STATE / "gitcreds").is_dir() else []:
            raw = f.read_text(errors="replace").strip() if f.is_file() else ""
            gv = gitcreds.givers(f.name)
            if gv:
                # Each person's own token: kept in their store, not
                # this one, and used for their own work while signed in.
                who = ", ".join(f"{names.get(u) or 'an account'}'s"
                                + (f" {accountkeys.forge_of(u, fid)['host']}" if accountkeys.forge_of(u, fid) else "")
                                for u, fid in gv)
                rows.append({"kind": "git", "name": f.name, "sealed": True, "go": ["project", f.name],
                             "uses": f"the token{'s' if len(gv) > 1 else ''} {who}, each in their own key store"})
                continue
            rows.append({"kind": "git", "name": f.name, "sealed": sealtext.is_sealed(raw),
                         "uses": "git push and pull for the space's repositories", "go": ["project", f.name]})
        # The dashboard's own TLS key, sealed under the install key.
        if tls.certificate_pem():
            rows.append({"kind": "tls", "name": "the dashboard's certificate", "sealed": tls._key_sealed(),
                         "uses": "https on the dashboard's own port: a node's channel, and the page where Connection says so", "go": ["settings", "connection"]})
        d = settings.load()
        for key, spec in settings.KEYS.items():
            if spec["kind"] == "secret" and d.get(key):
                rows.append({"kind": "setting", "name": self.KEPT_SETTINGS.get(key, (key, ""))[0],
                             "sealed": sealtext.is_sealed(str(d[key])),
                             "uses": self.KEPT_SETTINGS.get(key, ("", key))[1], "go": ["controller"]})
        for proj in signing._projects():
            for k in signing.key_names(proj):
                rows.append({"kind": "signing", "name": f"{proj}: {k}", "sealed": signing.at_rest(proj) == "sealed",
                             "uses": "signing the space's Android builds", "go": ["project", proj]})
        for uid, r in sorted(mfa.load().items()):
            t = (r or {}).get("totp") or {}
            if t.get("on"):
                rows.append({"kind": "two-factor", "name": names.get(uid) or uid, "sealed": bool(t.get("sealed")),
                             "uses": "the authenticator codes this account signs in with", "go": ["user", names.get(uid) or uid]})
        for uid in sorted(accountkeys._load()):
            rows.append({"kind": "account", "name": names.get(uid) or uid, "sealed": True,
                         "uses": "the key this account's own key store is sealed with", "go": ["user", names.get(uid) or uid]})
            for fg in accountkeys.forges_of(uid):
                rows.append({"kind": "forge", "name": f"{names.get(uid) or uid}: {fg['host']}"
                             + (f" ({', '.join(registry.label(p) for p in gitcreds.linked_projects(uid, fg['id']))})"
                                if gitcreds.linked_projects(uid, fg["id"]) else ""), "sealed": True,
                             "uses": f"their own git work{', as ' + fg['login'] if fg['login'] else ''}, "
                                     "kept under their key", "go": ["user", names.get(uid) or uid]})
        # The private keys nginx serves a name with and the one certificates
        # are asked for with, each account's share password, and what the
        # containers another system ran were set with.
        for k in nginxproxy.kept_keys():
            rows.append({"kind": "certificate", "name": k["name"], "sealed": k["sealed"],
                         "uses": "https for the names a node's nginx serves", "go": ["settings", "connection"]})
        for k in users.smb_kept():
            rows.append({"kind": "share", "name": k["name"], "sealed": k["sealed"],
                         "uses": "signing in to the shares, as Samba keeps it", "go": ["user", k["name"]]})
        if (apps_sealed := adoptapps.kept_sealed()) is not None:
            rows.append({"kind": "adopted", "name": "containers another system ran", "sealed": apps_sealed,
                         "uses": "their settings, environments among them, for the compose files to import", "go": ["controller"]})
        for n in nodes.node_list(all=True):
            for uid, seals in sorted((((n.get("reported") or {}).get("tokseal") or {}).get("sealed") or {}).items()):
                rows.append({"kind": "sign-in", "name": f"{names.get(uid) or uid} on {n['name']}", "sealed": True,
                             "uses": ", ".join(getattr(agents.get(a), "name", a) for a in sorted(seals or {}))
                             + " signed in there",
                             "go": ["agents", n["id"]]})
        return rows

    def _signing(self, req):
        """A project's Android signing keys. Each action is a row: a session's
        of SIGNING_SESSION_ACTS (it signs with aerie sign, under its dials,
        and never receives a key, the list's secrets or a backup), a
        person's of SIGNING_PERSON_ACTS (listing for whoever sees the space,
        signing a build for whoever works on it, the keys themselves for
        the signing area, the backup password for the space's owner). This
        walks the row and makes its one call."""
        name, act, who = field(req, "project"), field(req, "action"), self._who() or {}
        if who.get("session"):
            if self._session_elsewhere(name, SIGNING_ELSEWHERE):
                return None
            row = SIGNING_SESSION_ACTS.get(act) or SIGNING_SESSION_ACTS[""]
            if row.check and (no := row.check(name, req)):
                return self._json(*no)
            mode = self._dialed(name, row.dial, row.instead) if row.dial else "auto"
            if not mode:
                return None
            return self._json(*row.run(name, act, req, who, self._principal(), mode))
        if self._not_project(name):
            return None
        row = SIGNING_PERSON_ACTS.get(act) or SIGNING_PERSON_ACTS[""]
        if row.ask == "unlocked":
            if self._readonly(name):
                return None
        elif row.ask == "space-owner":
            # The space's owner's alone, AerieOS's owner included only when
            # it owns the space: the dashboard's accounts are not enough by
            # themselves.
            if users.uid_of(who) != membership.owner_of(name):
                return self._json({"error": f"only {name}'s owner ({membership.owner_name(name) or 'its owner'}) {row.owner_does}"}, 403)
        elif row.ask and self._refused(row.ask, name):
            return None
        return self._json(*row.run(name, act, req, who, self._principal(), ""))

    def _get_node_busy(self):
        """GET /api/node-busy: whether one of a project's nodes is quiet
        enough to time anything on (busy.report). For a session, its
        own project's nodes; for a person, any project they see. Another
        project's work there is counted, never named."""
        q = self._q()
        name = q.get("project", [""])[0]
        if self._session_elsewhere(name, "a session asks about its own space's nodes"):
            return None
        if self._not_project(name):
            return None
        if NODES_DOWN:
            return self._nodes_down()
        pr = prefs.get(name) or {}
        mine = [pr.get("node")] + list(pr.get("nodes") or []) if pr.get("node") else []
        want = q.get("node", [""])[0]
        nodes_here = [n for n in (nodes.node(i) for i in dict.fromkeys(mine) if i) if n]
        n = next((x for x in nodes_here if want in (x["id"], x["name"])), None) if want \
            else (nodes_here[0] if nodes_here else None)
        if not n:
            return self._json({"error": f"{want} is not one of {name}'s nodes" if want
                                        else f"{name} has no node"}, 404)
        jobs = nodes.jobs_for(node_id=n["id"], active=True, n=100)
        working = sum(1 for s in node_tmux_sessions()
                      if s.get("node_id") == n["id"] and (s.get("claude") or {}).get("state") == "working")
        return self._json(busy.report(n, jobs, working, project=name))

    def _get_signing_backup(self):
        """GET /api/signing-backup: a project's keystore for an administrator's
        own copy (signing.backup), which marks it backed up. Never a session's.
        A project whose owner set a backup password is refused here and
        downloads through the POST, which carries it in the body."""
        q = self._q()
        return self._signing_backup(q.get("project", [""])[0], q.get("route", [""])[0],
                                    q.get("key", ["default"])[0] or "default", None)

    def _post_signing_backup(self, req):
        """POST /api/signing-backup: the same, with the project's backup
        password in the body, never in a URL that lands in a log."""
        return self._signing_backup(field(req, "project"), field(req, "route"),
                                    field(req, "key") or "default", str(req.get("password") or ""))

    def _signing_backup(self, name, route, key, password):
        if (self._who() or {}).get("session"):
            return self._json({"error": "a session never receives a signing key"}, 403)
        # The signing area on the project itself, which asks
        # for the project on the account's own list too: an administrator
        # sees every project, and a key should not leave with somebody who
        # only sees it.
        if self._not_project(name) or self._refused("signing", name):
            return None
        if password is None and signing.backup_locked(name):
            return self._json({"error": f"{name}'s key backups need their password: Download backup in its "
                                        "settings asks for it"}, 403)
        no = signing.backup_refusal(name, password or "")
        if no:
            return self._json(*no)
        got, status = signing.backup(name, route, key, password or "")
        if status != 200:
            return self._json(got, status)
        return self._attachment(*got, "application/zip" if got[0].endswith(".zip") else "application/octet-stream")

    def _artifacts(self, req):
        """Push an .xpi from a project's dist/ to the paired phone, install
        an .apk there, or stop a push: phone.artifact_verb, behind the gates
        here."""
        # Seeing a project and being able to change it are different
        # questions now (users.may_work): an administrator is shown every
        # project and works on the ones they took on. The reads are named,
        # so an action added later is a write until somebody says otherwise.
        if not (name := self._project_asked(req, write=True)):
            return None
        who = self._who() or {}
        if field(req, "action") == "forget-capture":
            return self._json(*artifacts.forget_capture(name, field(req, "name")))
        # A build named with no version, which no sweep can judge: a person's Remove.
        if field(req, "action") == "forget-unnamed":
            return self._json(*artifacts.forget_unnamed(name, field(req, "path")))
        # A pin keeps an artifact from the dev builds' sweep, a person's.
        if field(req, "action") in ("pin", "unpin"):
            return self._json(*artifacts.pin(name, field(req, "path"), field(req, "action") == "pin",
                                             by=who.get("name") or ""))
        return self._json(*phone.artifact_verb(name, field(req, "action"), req,
                                               uid=users.uid_of(who), me=who.get("name") or "somebody",
                                               by=self._principal()))

    def _phone(self, req):
        """Pair, connect, and push an extension, and the asking: a session's
        ask for adb, root or a container, and a person's answer. phone.verb
        checks every argument against something already known (a discovered
        extension, an attached device, a Firefox that is actually installed)
        rather than taking it as given: this is one of the few places the
        page causes a program to run. Who may use which is here."""
        # NOT one gate for the whole endpoint. `ask` is what a session does
        # (aerie phone run --why ...) and `outcome` is it reading the answer;
        # the control on those is that a person sees the reason and decides,
        # one command at a time. Pairing, connecting, disconnecting and
        # deciding are a PERSON's, any account and not only an administrator:
        # a phone is its owner's, and phone.py holds the ownership (only the
        # account that connected one can disconnect it or answer for it,
        # and root on a shared sandbox is an administrator's whoever asks).
        # A session's token reaches none of them (SESSION_ACTIONS, at the gate).
        # The outcome of a request is the asking session's to read (scoped
        # to its project below) and an administrator's; not any account's
        # by id, since the output of a root command on a shared machine is
        # not a user's to browse.
        if field(req, "action") == "outcome" and not (self._who() or {}).get("session") \
                and not users.is_admin(self._who()):
            return self._json({"error": "an outcome is read by the session that asked, or an administrator"}, 403)
        act, nid = field(req, "action"), field(req, "node")
        body, code = phone.verb(act, req, self._who() or {}, fresh=lambda: self._phone_payload(
            node=nid, probe=act in ("connect", "disconnect", "pair")))
        if act in ("allow", "deny") and code == 200:
            _asks_past()                 # onto the history as it is answered
        return self._json(body, code)

    def _findings_log(self, req):
        """The Analysis view's log. Read-only by nature: the scan runs on the
        host and nothing here can write a finding, so `history` is the only
        action there is: the entries are made by findings.counts noticing the
        report changed."""
        if not (name := self._project_asked(req)):
            return
        if field(req, "action") != "history":
            return self._json({"error": "the findings log is read-only"}, 400)
        return self._json({"history": findings.history(
            name, limit=req.get("limit"), since=req.get("since"),
            find=field(req, "find"))})

    def _rules(self, req):
        """The operator's house rules for one project: the whole list, saved
        (rules.verb).

        A SESSION IS REFUSED HERE, by name. `aerie rules` having no write verb
        and the file tools being denied on the file cover what a session would
        do in the ordinary course of work; they do not cover a session with a
        shell and its own token, which authenticates as a principal with user
        rights over exactly this project, so without this the endpoint would
        have been the way around the whole arrangement. The only writer is a
        person signed in to this dashboard with the project on their list.
        """
        if not (name := self._space_write("rules", req)):
            return None
        return self._json(*rules.verb(name, field(req, "action"), req))

    def _global_rules(self, req):
        """The rules that apply to EVERY project: rules.global_verb.
        An administrator's.

        Per-project rules are the operator's for that project; a global one
        reaches projects the person saving it may not even work on, so this
        asks for admin where /api/rules asks only for the project. A session
        is refused the same way and for the same reason: its own token would
        otherwise be the way around the arrangement.
        """
        if self._refused("controller"):
            return None
        return self._json(*rules.global_verb(field(req, "action"), req))

    def _pending(self, req):
        """Approve or deny what a session has waiting (roadmap #27):
        pending.verb. The operator's, by name: a session's own token is
        refused here the way it is for the rules, because a session approving
        its own additions is the setting not existing."""
        if not (name := self._space_write("pending", req)):
            return None
        return self._json(*pending.verb(name, field(req, "action"), req))

    def _tests(self, req):
        """The hand-written half of the registry: testreg.verb."""
        if not (name := self._project_asked(req)):
            return
        # A run's start and end are not a write to the notebook: a locked
        # project's tests still run, and the record is memory the status
        # poll reads (testreg.running).
        act = field(req, "action")
        if act in ("begin", "end"):
            me = self._who() or {}
            req = dict(req, by=me.get("name") or "")
            return self._json(*testreg.verb(name, act, req))
        if self._readonly(name):
            return None
        return self._json(*testreg.verb(name, act, req))

    def _presence(self, req):
        """This browser is in a project's notebook, and who else is (roadmap
        #26): presence.heartbeat, for a signed-in account on a project it
        sees."""
        me = self._who()
        if not me:
            return self._json({"error": "not signed in"}, 401)
        name = field(req, "project")
        if name not in set(project_names(me)):
            return self._json({"error": f"not a space: {name}"}, 400)
        return self._json(presence.heartbeat(name, me.get("uid") or "",
                                             str(req.get("client") or "")[:64],
                                             field(req, "where"), leave=bool(req.get("leave"))))

    def _bugs(self, req):
        """Report, edit, or close one bug: bugs.verb, behind the gates here."""
        if not (name := self._notebook_write(req, reads=("history", "finished"))):
            return
        return self._json(*bugs.verb(name, field(req, "action"), req, sessions=sessions_anywhere,
                                     prefix=users.tmux_prefix(self._who())))

    def _memory(self, req):
        """Edit, create or delete one of this project's memories, rewrite
        their index, or read the history: memory.verb, behind the gates
        here."""
        act = field(req, "action")
        if not (proj := self._notebook_write(req, reads=("history",))):
            return None
        # Whose memories: the reader's own home, never the owner's.
        # A session's are the account's that started it.
        me = self._who() or {}
        return self._json(*memory.verb(proj, act, req, home_for(users.whose(me)),
                                       by=agents.SESSION_WORD if me.get("session") else "you"))

    def _create(self, req):
        """New project: a fresh local repo, a clone or a link, and what the
        dialog chose besides (projects.create_from_dialog)."""
        # An administrator's, for two reasons that both matter: a project this
        # account made would not be in the list it was given, so it would be
        # created and then invisible; and the clone dialog is one of the two
        # places a git token is stored (roadmap #27).
        if self._refused("create"):
            return None
        me = self._who()
        # Into a project (Add a repository on its card): one this
        # account sees and works on, which is not locked against it; the
        # repository then lives on the project's node.
        into = field(req, "project")
        if into:
            if self._not_space(into):
                return None
            if not users.may_work(me, into):
                return self._json({"error": f"{registry.label(into)} is not on your list of spaces: "
                                            "add it to your own list on the Users page first"}, 403)
            # What repositories a space holds is its owner's or an
            # administrator's, as the card draws Add repository
            # (New spaces Write and a place on the space
            # added one to somebody else's space).
            if not users.is_admin(me) and not membership.may_manage(me, into):
                return self._json({"error": f"a repository is added to {registry.label(into)} by its owner "
                                            "or an administrator"}, 403)
            if (bad := projects.locked_out(into, users.whose(me))):
                return self._json(bad, 403)
            return self._json(*projects.create_from_dialog(
                {**req, "_uid": users.uid_of(me)}, env=users.git_env(me, projects.sanitize_name(field(req, "name"))),
                account=me["name"] if me and users.uid_of(me) else "", may_node=lambda name: False))
        # On the nodes the account's New projects role names, when it names
        # any: a project made elsewhere, or on no
        # node, is refused by name. Its node is then the account's to set at
        # making it, though setting a node later is the Nodes area's.
        nid = field(req, "node")
        limited = roles.nodes_for(me, "newprojects", "write")
        if limited is not None and nid not in limited:
            names = [n["name"] for n in ([] if NODES_DOWN else nodes.node_list()) if n["id"] in limited] or limited
            return self._json({"error": f"a space you make goes on {', '.join(names)}: pick "
                                        + ("that node" if len(names) == 1 else "one of those nodes")}, 403)
        # The token a person gives is kept in their own key store:
        # who gave it is the server's to say (`_uid`).
        return self._json(*projects.create_from_dialog(
            {**req, "_uid": users.uid_of(me)}, env=users.git_env(me, projects.sanitize_name(field(req, "name"))),
            account=me["name"] if me and users.uid_of(me) else "",
            may_node=lambda name: (limited is not None and nid in limited)
            or not users.may(self._who(), "node", name)))

    def _profile(self, req=None):
        """The signed-in account's own settings (the Profile page): read on
        GET, saved on POST, by profiletab.py. Anybody signed in, because this
        is about themselves."""
        me, _uid = self._account()
        if not me:
            return None
        if req is None:
            # The nodes a sign-in may be made on, as _signin_node holds it.
            return self._json(*profiletab.view(me, self._node_scope(("nodes", "install", "configure"))))
        # An account that owes its second factor sets that up and changes
        # nothing else: a share password set here opened its shares, which
        # ask for no second factor of their own.
        if not field(req, "action").startswith("2fa-") and self._owes_second_factor():
            return self._json({"error": "a role of yours requires two-factor sign-in: set it up first", "two_factor_setup": True}, 403)
        payload, status, renamed = profiletab.verb(me, field(req, "action"), req, origin=self._origin())
        return self._json(payload, status, cookie=make_token(renamed, (self._who() or {}).get("lid", "")) if renamed else None)

    def _get_snapshots(self):
        """GET /api/snapshots?project=NAME: the days kept of the project's
        tree (snapshots.py), newest first, and how many it keeps. An
        administrator's, like a restore."""
        q = self._q()
        name = q.get("project", [""])[0]
        if self._refused("settings", name) or self._not_project(name):
            return None
        return self._json({"project": name, "keep": prefs.get(name)["snapshot_days"], "days": snapshots.days(name)})

    def _snapshots(self, req):
        """POST /api/snapshots: take one now, or restore the whole tree as of a
        day or one file of it (snapshots.restore, which snapshots the tree
        first so it can be undone). Never a session's: a session is what a
        restore may be undoing."""
        name = field(req, "project")
        if self._refused("settings", name) or self._not_project(name):
            return None
        act = field(req, "action")
        if act == "take":
            return self._result(snapshots.take(name))
        if act == "restore":
            return self._result(snapshots.restore(name, field(req, "day"), field(req, "path"),
                                                  who=self._principal()))
        if act in ("pin", "unpin"):
            r = snapshots.pin(name, field(req, "day"), act == "pin")
            if r.get("ok"):
                db.audit(self._principal(), f"snapshot-{act}", name, {"day": r["day"]})
            return self._result(r)
        return self._json({"error": "take, restore, pin or unpin"}, 400)

    def _get_transcripts(self):
        """GET /api/transcripts?project=NAME: the signed-in account's own
        conversations with Claude on that project, newest first
        (transcripts.mine); with audit=DAYS, what they did against the
        house rules that can be counted instead (transcripts.audit). Anybody signed in, their own only, a session
        included: on its own project and on one its project reads, it
        lists the account's conversations there for `aerie transcripts`."""
        me, uid = self._account(behind=True)
        if not me:
            return None
        q = self._q()
        if not (name := self._project_asked(query=q)):
            return
        if q.get("audit"):
            # `aerie rules audit`: the same conversations,
            # counted against the guards in effect on the project.
            try:
                days = max(1, min(90, int(q["audit"][0])))
            except ValueError:
                days = transcripts.AUDIT_DAYS
            guards = rules.guards(name)

            def judge(cmd, background=False):
                hit = rulehook.refused(guards, cmd, background)
                return hit[0]["name"] if hit else ""
            return self._json({"project": name, "audit": transcripts.audit(uid, name, judge, days)})
        # ...and the ones other accounts made visible to every session on
        # the project, each with whose it is (the Sessions view's Make visible).
        names = {u["uid"]: u["name"] for u in users.all_users()}
        return self._json({"project": name, "rows": transcripts.mine(uid, [name]),
                           "visible": transcripts.visible(uid, name, lambda u: names.get(u, u)),
                           "unfound": transcripts.unfound(uid, name)})

    def _transcripts(self, req):
        """POST /api/transcripts {project, id, action}: one of the signed-in
        person's own conversations deleted, or made visible to every session
        on the project (share) or private again (unshare): a person's, from
        the notebook's Sessions view, never a session's, which reads them.
        Or said something of: label and note {text}, keep and unkeep,
        which that person's own session may do too (aerie transcripts
        label), since it changes nothing but what its person reads of their
        own conversations."""
        me, uid = self._account(behind=True)
        if not me:
            return None
        sid, act = field(req, "id"), field(req, "action")
        # Of these four a person's own session may say too; the rest are the
        # person's alone, which SESSION_ACTIONS holds at the gate.
        said = act in ("label", "note", "keep", "unkeep")
        if not (name := self._project_asked(req)):
            return
        if act == "delete":
            r, st = transcripts.delete(uid, name, sid)
        elif act in ("share", "unshare"):
            r, st = transcripts.set_shared(uid, name, sid, act == "share")
        elif act in ("label", "note"):
            r, st = transcripts.annotate(uid, name, sid, **{act: str(req.get("text") or "")})
        elif said:
            r, st = transcripts.annotate(uid, name, sid, kept=act == "keep")
        else:
            return self._json({"error": "delete, share, unshare, label, note, keep or unkeep"}, 400)
        if st == 200 and act not in ("label", "note"):
            db.audit(self._principal(), f"conversation-{act}", name, {"id": sid})
        return self._json(r, st)

    def _get_transcript(self):
        """GET /api/transcript?project=NAME&id=SESSION: one of the signed-in
        account's own conversations with Claude on that project as a text
        file, every command and answer in it (transcripts.render); as JSON
        with as=json, which is what `aerie transcripts show` reads, and only its
        newest MB with tail=MB; as turns with as=turns, the dashboard's
        reader's (the newest 32 MB unless tail says). Anybody
        signed in, their own only, a session included on its own project
        and on one its project reads: the file is looked for under the
        account's own transcripts directory and nowhere else, so another
        account's id is simply not found."""
        me, uid = self._account(behind=True)
        if not me:
            return None
        q = self._q()
        if not (name := self._project_asked(query=q)):
            return
        if q.get("as", [""])[0] == "raw":
            # The file as Claude Code wrote it, for aerie transcripts fetch: a
            # synced node resuming a conversation it does not have.
            # Nothing when it is no longer than the copy the node has. The
            # account's own alone: one another account made visible is read
            # and downloaded, never carried on as this account's.
            f = transcripts.raw(uid, name, q.get("id", [""])[0])
            if f is None:
                return self._json({"error": "no such conversation of yours"}, 404)
            st = f.stat()
            try:
                have = int(q.get("have", ["-1"])[0])
            except ValueError:
                have = -1
            if st.st_size <= have:
                return self._json({"size": st.st_size}, 200)
            return self._send_file({"path": f, "ctype": "application/octet-stream",
                                    "headers": {"X-Mtime-Ms": str(st.st_mtime_ns // 1_000_000)}})
        # Another account's, made visible to every session on the project,
        # is read as its owner's; anything else of theirs is not found.
        uid = transcripts.owner_of(uid, name, q.get("id", [""])[0]) or uid
        try:
            tail = max(0, int(q.get("tail", ["0"])[0])) * 1024 * 1024
        except ValueError:
            tail = 0
        # The dashboard's reader: turns, the newest part of a long one.
        if q.get("as", [""])[0] == "turns":
            return self._json(*transcripts.turns(uid, name, q.get("id", [""])[0],
                                                 transcripts.zone(q.get("tz", [""])[0]), tail=tail or 32 * 1024 * 1024))
        text, fname = transcripts.render(uid, name, q.get("id", [""])[0],
                                         transcripts.zone(q.get("tz", [""])[0]), tail=tail)
        if text is None:
            return self._json({"error": fname}, 404)
        if q.get("as", [""])[0] == "json":
            return self._json({"name": fname, "text": text})
        return self._attachment(fname, text.encode("utf-8"), "text/plain; charset=utf-8")

    def _forge_access_post(self, req):
        """POST /api/forge-access {project, action: measure}: the token
        measured again, for the Permissions section's Measure; an account's
        on a project it may change."""
        if not (name := self._project_asked(req, write=True)):
            return None
        if field(req, "action") != "measure":
            return self._json({"error": "action: measure"}, 400)
        return self._json(forgeaccess.view(name, measure_now=True))

    def _forge(self, req):
        """POST /api/forge {project, verb, args}: one aerie forge verb,
        run here with the project's own token under what the token allows
        and the project's override, for a session on its own project or an
        account that may change it. Every call is audited."""
        me = self._who() or {}
        name = field(req, "project")
        if me.get("session"):
            if self._session_elsewhere(name, "a session works its own space's git host and no other"):
                return None
            if self._session_held("work", name):
                return None
        elif self._not_project(name) or self._readonly(name):
            return None
        verb = " ".join(str(req.get("verb") or "").split())[:40]
        body, code = forgeaccess.run(name, verb, req.get("args") or {})
        if verb not in ("whoami", "measure") or code >= 400:
            db.audit(self._principal(), "forge", name, {"verb": verb, "code": code,
                                                       "error": (body or {}).get("error", "") if isinstance(body, dict) else ""})
        return self._json(body, code)

    def _git_act(self, req):
        """The Git view's actions: fixed git commands on
        the project's tree on the controller, under the acting account's
        author and the project's own credentials (gitview.verb). An
        account's, never a session's (a session has aerie git), on a project it
        may see and has taken on, and not while the project is locked.
        Switching the tree's branch is refused while the owner's Claude
        session runs in the project directory, because that session is
        standing in it (gitview.in_use)."""
        me = self._who()
        if not me or not users.uid_of(me):
            return self._json({"error": "an account's, not a session's: a session uses aerie git"}, 403)
        name = field(req, "project")
        if self._not_project(name):
            return None
        if self._readonly(name):
            return None
        action = field(req, "action")
        # A branch is its session's (git.py not_yours): another account's is
        # an administrator's to merge, asked each time and never while that
        # session is working, and nobody else's. Before the check below,
        # which is about the tree a session stands in, not the branch.
        mine_ = gitview.not_yours(WORKSPACE / name, action, req.get("args") or {},
                                  users.uid_of(me), field(req, "kind"), admin=users.is_admin(me))
        if mine_.get("error"):
            return self._json(mine_, 403)
        if mine_.get("confirm"):
            return self._json({"error": mine_["confirm"].split("\n\n")[-1], "confirm": mine_["confirm"]}, 409)
        if (busy := gitview.in_use(name, action, req.get("args") or {}, users.uid_of(me))):
            return self._json({"error": busy}, 409)
        # A person's press is their own work: their own token first.
        acting = gitview.ACTING.set(users.uid_of(me))
        try:
            r = gitview.verb(name, action, req, me, prefix=users.tmux_prefix(me), principal=self._principal())
        finally:
            gitview.ACTING.reset(acting)
        # A person's Push lands what its environments deploy on a push,
        # as the branch stands now.
        if action == "push" and r.get("ok"):
            head = gitview._git(WORKSPACE / name, "rev-parse", "HEAD") or ""
            branch = (gitview._git(WORKSPACE / name, "symbolic-ref", "--short", "HEAD") or "").strip()
            if branch and head.strip():
                _deploy_on(name, "push", {branch: head.strip()}, users.uid_of(me) or "", str(me.get("name") or ""), False)
        return self._result(r)

    def _vms_iso_upload(self):
        """An ISO uploaded on the VMs page: VMs Write on the project the dialog
        is for, a person's (never a session's), streamed to the controller's
        spool and fetched from there by the node's job."""
        q = self._q()
        project = (q.get("project") or [""])[0]
        if not registry.is_project(project):
            return self._json({"error": "which space's VMs is it for? name one"}, 400)
        if self._refused("vms-write", project):
            return None
        n = self._content_length(bad=None)
        if n is None:
            return self._json({"error": "bad request"}, 400)
        return self._result(vms.iso_upload(self._principal(), self.rfile, n, (q.get("node") or [""])[0],
                                           (q.get("name") or [""])[0]))

    def _upload_archive(self):
        """Spool an archive for the create dialog; {id, name, size, kind}.
        The same gate as create, because it is the first half of one, and
        an upload that stops short of a project would otherwise be a way
        for a user account to fill the controller's disk."""
        if self._refused("create"):
            return None
        n = self._content_length(bad=None)
        if n is None:
            return self._json({"error": "bad request"}, 400)
        q = self._q()
        r = projects.spool_archive(self.rfile, n, (q.get("name") or [""])[0])
        return self._result(r)

    def _link(self, req):
        """Link a local repo to a repository on a host, say which kept tokens reach one, or allow a clone to push. projects.py.

        The create gate, because this is the create dialog's third mode and
        one of the places a git token is written, the same reason that gate
        covers the other two. It went ungated from the day it was added: the
        dialog is only drawn for an administrator, so nothing offered it, and
        nothing refused a request that arrived anyway.
        """
        # Git authentication Write on the space it links
        # (New spaces Write, kept from the create dialog, refused a
        # space's own owner), and its owner's alone (_not_link_owner).
        name = field(req, "name").strip()
        # Which of the asker's own kept tokens reach a repository, for the
        # dialog to offer in place of typing one again: asked of nothing but
        # their own key store, and never by a session.
        if field(req, "action") == "kept":
            who = self._who() or {}
            if not who or who.get("session"):
                return self._json({"error": "a person's key store is a person's to ask of"}, 403)
            return self._json(*projects.kept_tokens(users.uid_of(who), field(req, "url"), field(req, "forge")))
        if (registry.is_project(name) and self._refused("git-auth", name)) or self._not_link_owner(name):
            return None
        # A space with a remote and no push rights, given them where its
        # remote is: its owner's, as a link is.
        if field(req, "action") == "allow":
            return self._json(*projects.allow_push({**req, "_uid": users.uid_of(self._who())}))
        body, code = projects.link({**req, "_uid": users.uid_of(self._who())})
        # A project linked is a project whose CI is worth a first look now,
        # not at the next round.
        if code == 200:
            ciwatch.look_soon(field(req, "name").strip())
        return self._json(body, code)

    def _unlink(self, req):
        """Take the remote off a project, with the credential and the push
        grant that came with it. See projects.unlink: local, instant, and it
        touches no commit. Git authentication Write on it, as Link asks."""
        name = field(req, "name").strip()
        if (registry.is_project(name) and self._refused("git-auth", name)) or self._not_link_owner(name):
            return None
        body, code = projects.unlink(req)
        return self._json(body, code)

    def _project_job(self, req):
        """Stop the running project job, or clear the last one's outcome.

        The create gate, as for starting one: a clone or a link is the
        create dialog's, and without it any account could stop an
        administrator's clone halfway or clear a failure before they read it.
        """
        if self._refused("create"):
            return None
        return self._json(*projects.job_verb(req.get("action", "")))

    def _users(self, req):
        """The Users page's verbs. Thin, like _nodes: users.py owns the rules
        (that the owner cannot be deleted or demoted, that there is only ever
        one, what a password has to be), and this is the door.

        The owner protections live there rather than here on purpose. A rule
        enforced at the door holds for the door; a rule enforced in the store
        holds for `aerie users` too, and that is the one an operator reaches for
        when they are locked out.
        """
        act = field(req, "action")
        # Ahead of the admin gate, because this one is nobody else's business:
        # an account setting its OWN appearance. Everything below acts on
        # another account and is an administrator's.
        if act == "prefs":
            me, _uid = self._account()
            if not me:
                return None
            return self._json(*users.own_prefs(me["name"], req.get("prefs")))
        if self._refused("admin"):
            return None
        me = self._who() or {}
        # An account's device signed out by an administrator.
        if act == "device-signout":
            target = (users.load().get("users") or {}).get(field(req, "name"))
            if not target:
                return self._json({"error": f"no account called {field(req, 'name')}"}, 400)
            # Whose account it is, asked as of every other change to one:
            # the owner's, an administrator's and one that holds more than
            # the asker are not signed out by somebody who is none of them.
            if (why := users._verb_refused("device-signout", req, me)):
                return self._json({"error": why}, 403)
            return self._result(devices.revoke({"name": field(req, "name"), **target}, field(req, "device"),
                                               by=me.get("name", "")))
        return self._result(users.verb(act, req, lambda: set(project_names(me)),
                                       may_change=lambda p: membership.member_refusal(
                                           me, p, joining=field(req, "name") == me.get("name")), me=me))

    def _roles(self, req):
        """POST /api/roles: assign (an account's Everywhere roles and its
        roles on each project, as far as the asker may), set
        (make or change a role: its scope, its areas and note) or remove
        one; owner and admin are built in and refuse both. Roles themselves
        are an administrator's."""
        act = field(req, "action")
        if act == "assign":
            me = self._who() or {}
            return self._json(*users.assign(me, field(req, "name"),
                                            req.get("roles") if isinstance(req.get("roles"), list) else None,
                                            req.get("project_roles") if isinstance(req.get("project_roles"), dict) else None,
                                            may_join=lambda p: membership.member_refusal(
                                                me, p, joining=field(req, "name") == me.get("name"))))
        if self._refused("admin"):
            return None
        if act == "set":
            # A role held by somebody keeps its kind: an Everywhere role is
            # given to the account and a project role on a project, so a
            # change of kind would leave every holder holding it in the
            # wrong place and silently without it.
            was = roles.get(field(req, "name"))
            want = field(req, "scope") or "projects"
            if was and not was.get("builtin") and was.get("scope") != want:
                held = sorted(u["name"] for u in users.all_users()
                              if field(req, "name") in (users.get(u["name"]) or {}).get("roles", [])
                              or any(field(req, "name") in rs for rs in
                                     ((users.get(u["name"]) or {}).get("project_roles") or {}).values()))
                if held:
                    return self._json({"error": f"{', '.join(held)} {'holds' if len(held) == 1 else 'hold'} "
                                                f"{field(req, 'name')}: take it off first, or make a new role "
                                                "of the other kind"}, 400)
            # Nobody writes into a role what they do not hold: Accounts and
            # roles Write through a role of one's own is this door too, and
            # was every other area's with it.
            me = self._who() or {}
            perms = req.get("perms") if isinstance(req.get("perms"), dict) else {}
            only = req.get("only") if isinstance(req.get("only"), dict) else {}
            if not users.is_admin(me) and (past := roles.beyond(me, {"scope": want, "perms": perms, "only": only})):
                return self._json({"error": f"a role is given no area its maker does not hold, and you do not hold "
                                            f"{roles.areas_said(past)} at that level: an administrator sets those"}, 403)
            # ...nor writes over one that holds more than they do: what the
            # new record holds was asked, never what it takes from a role
            # others hold.
            if (why := users.role_refused(me, field(req, "name"))):
                return self._json({"error": why}, 403)
            return self._result(roles.set_role(field(req, "name"), want,
                                               req.get("perms") if isinstance(req.get("perms"), dict) else {},
                                               field(req, "note"),
                                               only=req.get("only") if isinstance(req.get("only"), dict) else {}))
        if act in ("two-factor", "remove") and (why := users.role_refused(self._who() or {}, field(req, "name"))):
            # A role that holds more than the asker, the administrators' own
            # among them: its second-factor rule and the role itself are not
            # theirs to take away.
            return self._json({"error": why}, 403)
        if act == "two-factor":
            # Require a second factor of everybody holding this role.
            r = roles.set_two_factor(field(req, "name"), req.get("on") is True)
            if r.get("ok"):
                db.audit(self._principal(), "role-two-factor", r["name"], {"on": r["two_factor"]})
            return self._result(r)
        if act == "remove":
            r = roles.remove(field(req, "name"))
            if r.get("ok"):
                # ...and off every account that held it.
                r["held_by"] = users.forget_role(r["name"])
            return self._result(r)
        return self._json({"error": "unknown action"}, 400)

    def _toolchains(self, req):
        """Queue installs or removals of the toolchains the Tools card
        offers: an administrator's, and toolchains.verb says what each
        action does with which names."""
        # By grant, on the node named: an administrator's
        # everywhere, a role of your own where it says.
        if self._refused_on_node("toolchains-write", field(req, "node")):
            return
        # A hosting-only node is offered none, and one asked for is refused
        # in a sentence rather than queued for its agent to refuse.
        if req.get("action") in ("install", "update") and (why := nodes.builds_elsewhere(field(req, "node"))):
            return self._json({"error": why}, 409)
        # A pack whose recipe was removed is installed nowhere new.
        if req.get("action") == "install":
            gone = sorted(str(n) for n in req.get("names") or [] if isinstance(n, str) and toolpacks.removed(n))
            if gone:
                return self._json({"error": f"{', '.join(gone)} was removed from the Library: add it again to install it"}, 409)
        # A shipped toolchain nobody has proven is not installed: the Library
        # does not list it, and a name asked for by hand is refused in a
        # sentence.
        if req.get("action") == "install":
            held = sorted(str(n) for n in req.get("names") or []
                          if isinstance(n, str) and n in toolchains.shipped_names() and n.replace(":", "-") in proofs.held_back())
            if held:
                return self._json({"error": f"{', '.join(held)} has not been proven on this release, so it is not installed"}, 409)
        # An agreement (Google's Android SDK terms, NVIDIA's CUDA license) is
        # a person's to accept, by name, before anything installs under it;
        # the page asks, and the acceptance is on the record.
        if req.get("action") == "install":
            need = toolchains.agreements(req.get("names") or [])
            given = req.get("accept") if isinstance(req.get("accept"), list) else []
            if (missing := [t for t in need if t["label"] not in given]):
                return self._json({"error": "installing this accepts " + " and ".join(t["label"] for t in missing)
                                            + ": accept it in the Library first",
                                   "accept": missing}, 409)
            if need:
                db.audit(self._principal(), "terms-accepted", ",".join(map(str, req.get("names") or []))[:200],
                         {"terms": [t["label"] for t in need], "node": field(req, "node")})
        r, status = toolchains.verb(req.get("action"), req, self._principal())
        # What a person chose to end on the node so the install could go on,
        # kept with who chose it.
        if isinstance(r, dict) and r.get("end"):
            db.audit(self._principal(), "toolchain-holders-ended", ",".join(map(str, req.get("names") or []))[:200],
                     {"node": field(req, "node"), "pids": r["end"]})
        return self._json(r, status)

    def _toolpacks(self, req):
        """POST /api/toolpacks: look at a tool pack by its repository's
        address, or at one made here from a pasted manifest or an uploaded
        archive (/api/upload-archive's id), an address whose folder holds
        a Docker app's bbapp.json answered as that app (nasapps.look, kept
        by /api/nasapps); add it as it was shown; read a
        pack made here's manifest back for Edit; or remove it. Four more
        only read: check (the pack builder's manifest text, a Docker app's
        with its compose, held by the validator an Add is: {ok, errors,
        gaps, unread, held}), pointer (a builder's pointer file's text as
        the repository, folder and commit it names; a preview that sends
        the same text says where its copy of the manifest differs), heads
        (each sideloaded pack's repository asked for its newest commit)
        and pointer-of (a kept pack's pointer file for a submission).
        Curate's, since a pack joins every node's catalog. A session
        asks for a tool by name (aerie tool install), a
        toolchain AerieOS ships or a pack of the vetted catalog, to be
        installed on the node it runs on, as its project's Install a tool
        pack dial says."""
        me = self._who() or {}
        if me.get("session"):
            sess = me["session"]             # install alone reaches here (SESSION_ACTIONS)
            if self._session_held("toolchains-write", sess):
                return None
            # Whose session, and which nodes its space works on, are read
            # here from the token: the project it proves and the account it
            # was minted for. The node the request names counts only among
            # those (toolchains.session_node).
            pf = prefs.get(sess) or {}
            return self._json(*toolchains.session_install(
                sess, req, mine=[] if NODES_DOWN else [pf.get("node") or "", *(pf.get("nodes") or [])],
                uid=me.get("seat") or "", mode=pf.get("installpacks") or "ask",
                asker=me.get("name") or "", shown=roles.shown(sess)))
        if self._refused("curate"):
            return None
        action = req.get("action")
        shipped = {r["name"] for r in toolchains.load_toolchains()}
        by = (self._who() or {}).get("name") or ""
        if action == "preview" and ("text" in req or field(req, "archive")):
            r = toolpacks.stage(req.get("text") if isinstance(req.get("text"), str) else None,
                                field(req, "archive"), shipped)
        elif action == "preview":
            # From the catalog: at the commit it pins, the
            # archive's sha256 checked too.
            pin = _catalog_pin(field(req, "url"), field(req, "commit"), field(req, "sha256"), field(req, "path")) if field(req, "sha256") else None
            r = toolpacks.fetch(field(req, "url"), field(req, "commit"), shipped=shipped, sha256=field(req, "sha256"), path=field(req, "path"),
                                official=bool(pin) and pin.get("tier") == "official",
                                against=toolpacks.pointer_against(req.get("pointer"), field(req, "url"), field(req, "commit"), field(req, "path")))
            # A typed or a pointer's address whose folder holds a Docker
            # app and no pack: looked at as the app it is.
            if r.get("app") and not field(req, "sha256"):
                r = nasapps.look(field(req, "url"), field(req, "commit"), field(req, "path"),
                                 against=toolpacks.pointer_against(req.get("pointer"), field(req, "url"), field(req, "commit"), field(req, "path")))
        elif action == "check":
            r = nasapps.checked(req.get("text"), req.get("compose")) if field(req, "kind") == "app" else toolpacks.checked(req.get("text"), shipped)
        elif action == "pointer":
            r = toolpacks.pointer_said(req.get("text"))
        elif action == "heads":
            r = toolpacks.heads()
        elif action == "pointer-of":
            r = toolpacks.pointer_of(field(req, "name"))
        elif action == "add" and field(req, "staged"):
            r = toolpacks.add_staged(field(req, "staged"), by, shipped, may_root=users.is_admin(me))
        elif action == "add" and field(req, "sha256"):
            # The tier is the signed index's, never the request's: a
            # sha256 is taken only for the pin the index names.
            pin = _catalog_pin(field(req, "url"), field(req, "commit"), field(req, "sha256"), field(req, "path"))
            if not pin:
                return self._json({"error": "that commit is not the one the vetted catalog pins: Refresh the catalog and Look again"}, 400)
            r = _pack_from_catalog(pin, by, may_root=users.is_admin(me))
        elif action == "add":
            r = toolpacks.add(field(req, "url"), field(req, "commit"), by, shipped, path=field(req, "path"), may_root=users.is_admin(me))
        elif action == "source":
            r = toolpacks.source(field(req, "name"))
        elif action == "where":
            # Asked before Remove's confirm: refused here, saying where, while
            # a node's store holds it.
            r = toolpacks.where_said(field(req, "name"), toolchains.installed_where(field(req, "name")))
        elif action == "remove":
            r = toolpacks.remove(field(req, "name"), toolchains.installed_where(field(req, "name")))
        else:
            return self._json({"error": "a tool pack is previewed, checked, added, read or removed"}, 400)
        if r.get("error"):
            return self._json(r, 400)
        if action not in ("preview", "source", "check", "pointer", "heads", "pointer-of"):
            toolchains.refresh_packs()
        # The icon's own bytes are the kept file's, never an answer's:
        # what Look says of it is its type and its size.
        if isinstance(r, dict) and r.get("icon_bytes"):
            raw, ext = r.pop("icon_bytes")
            r["icon_said"] = {"type": ext, "bytes": len(raw)}
        return self._json(r)

    def _emulator(self, req):
        """Add system images to a node, or remove one: a job there, against
        its toolchain store. An id must be one the tab was drawn from (add)
        or one the node reported (remove): what reaches a command line is a
        string this server handed out."""
        if self._refused("toolchains-write"):
            return
        if NODES_DOWN:
            return self._nodes_down()
        action, nid = req.get("action"), field(req, "node")
        # ...on that node: a role holding Toolchains on named nodes.
        if self._refused_on_node("toolchains-write", nid):
            return
        # A project's phone off the node, one this account sees.
        if action == "phone-remove":
            project = field(req, "project")
            if not project or not (users.is_admin(self._who()) or users.may_see(self._who(), project)):
                return self._json({"error": "which of your spaces?"}, 400)
            return self._result(nodes.node_avd_remove(self._principal(), nid, project,
                                                      field(req, "uid"), field(req, "name")))
        iid = req.get("images") if isinstance(req.get("images"), list) else field(req, "image")
        if action not in ("add", "remove"):
            return self._json({"error": "an image is added or removed"}, 400)
        return self._result(emulator.node_job(self._principal(), nid, action, iid))

    def _changelog(self, req):
        """Write back the Unreleased section a person rearranged:
        changelog.editor_verb.

        A session does not get this. The CLI verbs it has (add, edit, merge,
        split, rm) each say what they are doing to one entry; handing it the
        whole section would make "the changelog is the operator's arrangement"
        a convention rather than a rule. The route's gate (ROUTE_GATES)
        names the verbs in its refusal.
        """
        name = field(req, "project")
        # A role that reads the project does not rearrange its changelog
        # either: the Save was live for it, and went through.
        if self._not_project(name) or self._readonly(name):
            return
        out, code = changelog.editor_verb(name, req)
        # A line written for fixed bugs is tied to them in the
        # notebook, by the words it was written with.
        if code == 200 and req.get("action") == "line" and out.get("words"):
            for b in (req.get("bugs") or [])[:20]:
                bugs.link_changelog(name, b, out["words"])
        return self._json(out, code)

    def _nodelog(self, req):
        """A machine's own log, for a person whose role holds the Debug
        grant. A session reads none (DIAG_ELSEWHERE)."""
        if NODES_DOWN:
            return self._nodes_down()
        who = self._who() or {}
        if who.get("session"):
            return self._json({"error": DIAG_ELSEWHERE}, 403)
        if self._refused("debug"):
            return None
        r = nodes.log_read_named(self._principal(), field(req, "node"), field(req, "stream"), req.get("lines"))
        return self._result(r, 403)

    def _diag(self, req):
        """The controller's diagnostics (diag.py), for a person whose role
        holds the Debug grant; a session reads none (_diag_why). POST, so
        each read is in the audit trail."""
        if self._diag_refused():
            return None
        want = req.get("sections") if isinstance(req.get("sections"), list) else None
        # ...the log section's own: how many lines, which of them, which
        # log and which start (diag.log).
        lo = {k: req[k] for k in ("lines", "grep", "stream", "boot") if k in req}
        r = diag.report([str(x) for x in want] if want else None, log_opts=lo)
        return self._result(r)

    def _diag_why(self):
        """Why this caller may not read the controller's diagnostics, or "":
        see _diag. Asked, never written: _diag_refused writes it."""
        who = self._who() or {}
        if who.get("session"):
            return DIAG_ELSEWHERE
        return users.may(who, "debug")

    def _diag_refused(self):
        """True, with the refusal written, unless this caller may read the
        controller's diagnostics: see _diag. The reports sessions make about
        AerieOS are read and acted on behind the same gate."""
        who = self._who() or {}
        if who.get("session"):
            why = self._diag_why()
            if why:
                self._json({"error": why}, 403)
                return True
            return False
        return self._refused("debug")

    def _reports(self, req):
        """Problems with AerieOS itself, reported by any project's session
        (reports.py, aerie report). Anybody signed in adds one for a project they
        may see, and a session only for its own. A person reads, deletes and
        clears them on Controller settings, so its gate is that page's
        (not a debug feature); a session reads them behind
        the diagnostics' own gate, since that is where it reads them (aerie diag
        reports)."""
        me = self._who() or {}
        sess = me.get("session") or ""
        act = field(req, "action")
        name = str((users.account_of(me) or {}).get("name") or "")
        if act == "add":
            # Only the server attaches a conversation, never the caller.
            req.pop("_conversation", None)
            proj = sess or field(req, "project")
            # A person's report about no project in particular (the header's
            # Report a bug): heard from any account, with
            # no project to check.
            if not sess and not proj:
                return self._json(*reports.own_verb(act, "", req, by=f"{name} (from the dashboard)"))
            if not sess and self._not_project(proj):
                return None
            # A person reports from a project they work on:
            # an administrator shown every project but not on this
            # one cannot start a session here, so has nothing of its to report.
            if not sess and not users.may_work(me, proj):
                return self._json({"error": f"you are not on {proj}, so a bug from there is not yours to "
                                            "report: ask to be added, or report from a space you work on"}, 403)
            # The dial is Claude's (Agents may: Report AerieOS bugs): a
            # person reporting from a project's row is always heard.
            if sess and prefs.get(proj)["report"] == "deny":
                return self._json({"error": f"reporting AerieOS bugs is off for {proj}: its "
                                            "settings, Agents may: Report AerieOS bugs. A "
                                            "problem goes into this space's tracker"}, 403)
            # The person's latest conversation on the project, when they
            # ticked Include it: theirs only, found and
            # rendered here, never named by the page.
            if not sess and req.get("include_conversation"):
                uid = users.whose(me)
                rows = transcripts.mine(uid, [proj])
                if rows:
                    text, _ = transcripts.render(uid, proj, rows[0]["id"])
                    if text:
                        req["_conversation"] = {"id": rows[0]["id"], "text": text}
            # A person's report says it came from the dashboard, so the
            # diagnostics tell it from a session's `aerie report`.
            return self._json(*reports.own_verb(act, proj, req, by=name if sess else f"{name} (from the dashboard)"))
        # Clearing is a person's, from Controller settings, whatever a
        # session may otherwise read here.
        if act in ("clear", "delete") and sess:
            return self._json({"error": "deleting reports is a person's, from "
                                        "Controller settings"}, 403)
        # A person's are Controller settings' (reading them its read, deleting
        # its write); a session reads none (DIAG_ELSEWHERE).
        if not sess:
            if self._refused("controller" if act in ("clear", "delete") else "controller-read"):
                return None
        elif self._diag_refused():
            return None
        return self._json(*reports.diag_verb(act, req, by=name, principal=self._principal()))

    def _doctor(self, req):
        """Re-run aerie doctor now and answer with the fresh verdict.

        Synchronous on purpose: the caller pressed a button asking for an
        answer, and the threading server keeps everything else responsive
        while this one connection waits the half-minute a bad network takes.
        """
        if self._refused("controller"):
            return None
        doctor.refresh(wait=True)
        return self._json(doctor.payload())

    def _pin(self, req):
        """Pin or unpin a command: macros.pin."""
        # One set for everybody, so an administrator's: the project pins
        # beside it are each person's own since 27 Sep, this is not.
        if self._refused("command-pin"):
            return None
        return self._json(*macros.pin(req.get("name", ""), bool(req.get("pinned"))))

    def _get_schedules(self):
        """GET /api/schedules: every schedule, its words, its next run
        and its last run's state, and the nodes it may run on. Read on
        Schedules; never a session's, whatever its token holds."""
        who = self._who() or {}
        if self._refused("schedules-read"):
            return
        rows = schedules.listing()
        for r in rows:
            last = r.get("last") or {}
            if last.get("job"):
                last["state"] = _job_state(last["job"])
            # A space's own says its space and what a run does, and where.
            if r.get("space"):
                r["does"] = spaceschedules.said(r.get("project") or "", r["space"])
                r["space_name"] = registry.label(r.get("project") or "") or r.get("project") or ""
                r["node"], r["node_name"] = spaceschedules.node_of(r.get("project") or "", r["space"])
                r.pop("uid", None)
        # The controller first, as itself (its own runner, as the controller's
        # account), then every enrolled node.
        ns = [{"id": n["id"], "name": "the controller" if n.get("kind") == "local" else n["name"],
               "sandbox": bool((n.get("reported") or {}).get("sandbox")), "state": n.get("state", ""),
               "controller": n.get("kind") == "local"}
              for n in (nodes.node_list() if not NODES_DOWN else []) if n.get("kind") in ("agent", "local")]
        return self._json({"schedules": rows, "nodes": ns, "may": not users.may(who, "schedules")})

    def _schedules(self, req):
        """POST /api/schedules: save (add or change, turning one on or
        off among them), remove, or run now. Write on Schedules; never a
        session's."""
        if self._refused("schedules"):
            return
        act, by = field(req, "action"), self._principal()
        if act in ("save", "run", "remove"):
            # ...as the record stands, and as a save would have it stand: one
            # that runs as root is not made a job by whoever may not run it.
            was = schedules.get(field(req, "id")) or {}
            after = {**was, **{k: req.get(k) for k in ("as", "node", "system") if k in req}}
            for s in ([was] if was else []) + ([after] if act == "save" else []):
                if (why := schedule_not_theirs(self._who() or {}, s)):
                    return self._json({"error": why}, 403)
        if act == "save":
            r = schedules.save(req, by)
            if r.get("schedule"):
                db.audit(by, "schedule-save", r["schedule"]["id"], {"on": r["schedule"].get("on"),
                                                                 "cron": r["schedule"].get("cron")})
        elif act == "remove":
            r = schedules.remove(field(req, "id"))
            if r.get("ok"):
                db.audit(by, "schedule-remove", field(req, "id"), {})
        elif act == "run":
            s = schedules.get(field(req, "id"))
            if not s:
                return self._json({"error": "no such schedule"}, 404)
            if not s.get("node") and not s.get("space"):
                return self._json({"error": "pick the node it runs on first"}, 400)
            r = schedules.fire({**s, "person": True, "run_by": by} if s.get("space") else s, by, schedule_queue)
        else:
            return self._json({"error": "action is save, remove or run"}, 400)
        return self._result(r)

    def _space_schedules(self, req):
        """POST /api/space-schedules {project, action: ls|add|pause|resume|run|rm,
        name, cron, does, args, why}: a space's own schedules, each one of its
        named actions and never a script (spaceschedules.py), from a session
        as `aerie schedule` and from a person at the space's pages. A session
        reaches its own space's alone, under its Set schedules dial and the
        action's own: deny refuses, ask puts the schedule to a person on the
        bell, auto makes it; and never past what its account may do with the
        action itself. A person, who has taken the space on, pauses, turns
        on, runs and removes with the action's own grant, and adds none: a
        schedule is asked for by the space's agents."""
        me = self._who() or {}
        sess = me.get("session")
        name = field(req, "project") or sess or ""
        if sess and self._session_elsewhere(name, "a session reaches its own space's schedules alone"):
            return None
        if not registry.is_project(name):
            return self._json({"error": f"not a space: {name}"}, 400)
        act = field(req, "action") or "ls"
        if act == "ls":
            if not sess and self._not_project(name):
                return None
            return self._json(spaceschedules.listing(name) | {"may": not sess and not self._space_schedule_why(name)})
        # Who asks, by the account a session works for, as a rebuild's ask says it.
        asker = str(((users.account_of(me) if sess else me) or {}).get("name") or "")
        by = self._principal()
        if act == "add":
            if not sess:
                return self._json({"error": "a space's schedule is asked for by its agents: aerie schedule add, in a session there"}, 400)
            if not self._dialed(name, "schedules", "; a person changes that in the space's settings"):
                return None
            does = field(req, "does")
            if self._session_held("deploy" if does == "deploy" else "docker-write", name):
                return None
            return self._json(*spaceschedules.add(name, req, uid=users.whose(me) or "", asker=asker, principal=by))
        if not sess:
            if (why := self._space_schedule_why(name)):
                return self._json({"error": why}, 403)
            if self._readonly(name):
                return None
        return self._json(*spaceschedules.change(name, act, field(req, "name"), session=bool(sess),
                                                  by=asker if not sess else f"a session of {asker}" if asker else "a session",
                                                  principal=by, queue=schedule_queue))

    def _get_space_schedules(self):
        """GET /api/space-schedules?project=: one space's own schedules for
        its Docker view, each with its timetable in words, what a run does,
        its next run and its last run's state; and whether this account
        runs, pauses and removes them. Whoever reads the space."""
        name = self._project_asked()
        if not name:
            return None
        got = spaceschedules.listing(name)
        for r in got["schedules"]:
            if (r.get("last") or {}).get("job"):
                r["last"]["state"] = _job_state(r["last"]["job"])
        who = self._who()
        got["may"] = not (self._space_schedule_why(name) or users.may(who, "write", name)
                          or projects.locked_out(name, users.whose(who)))
        return self._json(got)

    def _space_schedule_why(self, name):
        """Why this person may not change a space's schedules, or "": Docker
        Write on the space, as a container's own buttons ask."""
        return users.may(self._who(), "docker-write", name)

    def _get_root_hooks(self):
        """GET /api/root-hooks: every startup hook in the state's
        startup.d, what it says, whether the start runs it as root, and
        whether it runs (approved, changed since, new). Read on Controller Read."""
        if self._refused("controller-read"):
            return None
        return self._json(roothooks.listing())

    def _get_clusters(self):
        """GET /api/clusters: the Kubernetes clusters this
        install may deploy to, each with its facts as last asked; never a
        credential. Read on Clusters Read, cluster by cluster where a role
        holds it on some (roles.INSTANCE_AREAS): the ones it reads, each
        saying whether it may be changed, and whether one may be added."""
        if self._refused("clusters-read"):
            return None
        who = self._who()
        # What runs on each is asked again where it is older than a minute,
        # and the page redraws as the answers land.
        clusters.refresh_stale()
        got = clusters.listing()
        got["clusters"] = [c for c in got["clusters"] if not users.may_instance(who, "clusters-read", c["id"])]
        for c in got["clusters"]:
            c["may"] = not users.may_instance(who, "clusters", c["id"])
            # The spaces each deploys for, which Forget names before it asks.
            c["spaces"] = [registry.label(k) for k in kube.using(c["id"])]
        got["may_add"] = not users.may_instance(who, "clusters", "")
        # Each node running k3s not on the page yet, offered as one press
        # where this account may add a cluster and configure that node.
        got["k3s"] = [] if not got["may_add"] else [
            {"node": n["id"], "name": n.get("name") or n["id"]} for n in nodes.node_list()
            if k3s.service_deployed(n["id"]) and not k3s.service_row(n["id"])["cluster"]
            and not users.may_node(who, "configure", n["id"])]
        return self._json(got)

    def _clusters(self, req):
        """POST /api/clusters {action: add, name, kubeconfig} | {action:
        from-k3s, node, name} | {action: test|rename|forget, id}:
        a cluster added once its API answers (from a kubeconfig, or the
        k3s a node runs, which is Configure on that node too), asked again,
        renamed or forgotten here (nothing on the cluster changes). Clusters Write, an administrator's unless a role
        gives it; a session never reaches it (SESSION_ROUTES)."""
        act, cid, by = field(req, "action"), field(req, "id"), self._principal()
        # Add is a new cluster, which a role holding Clusters on some alone
        # does not reach; the rest act on one, by its own level.
        if self._refused_instance("clusters", "" if act == "add" else cid, (clusters.listing_one(cid) or {}).get("name", "")):
            return None
        if act in ("add", "from-k3s"):
            if act == "from-k3s" and self._refused_on_node("configure", field(req, "node")):
                return None
            r = clusters.add(req.get("kubeconfig"), field(req, "name"), by) if act == "add" \
                else k3s.add_cluster(field(req, "node"), field(req, "name"), by)
            if r.get("ok"):
                connections.added("cluster", r["cluster"]["id"], by=by)
                db.audit(by, "cluster-add", r["cluster"]["id"], {"name": r["cluster"]["name"], "server": r["cluster"]["server"]})
            return self._json(r, 200 if r.get("ok") else 400)
        if act == "test":
            r = clusters.test(cid)
            return self._json(r, 200 if r.get("cluster") else 404)
        if act == "rename":
            r = clusters.rename(cid, field(req, "name"))
            if r.get("ok"):
                db.audit(by, "cluster-rename", cid, {"name": r["cluster"]["name"]})
            return self._json(r, 200 if r.get("ok") else 400)
        if act == "forget":
            r = clusters.forget(cid)
            if r.get("ok"):
                connections.gone("cluster", cid)
                db.audit(by, "cluster-forget", cid, {})
            return self._json(r, 200 if r.get("ok") else 404)
        return self._json({"error": "action is add, from-k3s, test, rename or forget"}, 400)

    def _get_deploy(self):
        """GET /api/deploy?project=: the space's environments,
        each with its cluster's name, and the clusters this account may pick
        one from (Clusters Read; none, with why, otherwise). Deploy Read on
        the space."""
        name = self._project_asked()
        if not name or self._refused("deploy-read", name):
            return None
        key, who = repos.key_of(name), self._who()
        kept = clusters.listing()["clusters"]
        readable = [c for c in kept if not users.may_instance(who, "clusters-read", c["id"])]
        pick = "" if readable else users.may(who, "clusters-read") or "your roles read none of the clusters kept"
        # Who may change them, as _deploy asks it, said on the section.
        why = users.may(who, "settings", name) or users.may(who, "write", name) \
            or (projects.locked_out(name, users.whose(who)) or {}).get("error", "") \
            or ("picking a cluster is Clusters Read" if pick and not kube.envs(key) else "")
        envs = [dict(e, deploys=deploys.history(key, e["name"])) for e in kube.envs(key)]
        # What each repository of the space deploys, and whether this
        # account may draft a chart into its tree (step 4).
        rows = [deploys.repo_facts(r) | {"may_draft": not users.may(who, "write", r)}
                for r in (repos.members(key) or [name])]
        return self._json({"envs": envs, "kept": len(kept), "may": not why, "why": why, "repos": rows,
                           # ...and whether this account deploys there (the
                           # Kubernetes view's Deploy, Roll back, Restart
                           # and Scale): Deploy Write on the space.
                           "may_deploy": not (users.may(who, "deploy", name) or users.may(who, "write", name)
                                              or projects.locked_out(name, users.whose(who))),
                           "clusters": [{"id": c["id"], "name": c["name"]} for c in readable]})

    def _deploy(self, req):
        """POST /api/deploy {project, action: save, env, was} | {project,
        action: remove, name}: an environment added or changed
        once its namespace is ready on its cluster, or taken off the space's
        list (its namespace stays on the cluster). Space settings Write on
        the space, and Clusters Read to name a cluster; a session never
        reaches it. {project, action: deploy, env, ref} | {project, action:
        rollback, env} (step 4): the repository at that branch, tag or commit
        built and deployed there, or the last deploy that succeeded before
        the newest deployed again; Deploy Write on the space. {project,
        action: draft}: Draft from the compose, a Helm chart written into the
        repository's tree at deploy/chart, uncommitted; its Write."""
        act = field(req, "action")
        if act in ("deploy", "rollback"):
            return self._deploy_run(req, act)
        if act == "draft":
            # A chart into the repository's tree, uncommitted: a write to
            # its tree, so its Write.
            repo = self._space_write("write", req)
            if not repo:
                return None
            r = deploys.draft(repo, registry.label(repo) or repo)
            if r.get("ok"):
                db.audit(self._principal(), "deploy-draft", repos.key_of(repo), {"repo": repo, "paths": r["paths"]})
            return self._json(r, 200 if r.get("ok") else 400)
        name = self._space_write("settings", req)
        if not name:
            return None
        key, by = repos.key_of(name), self._principal()
        if act == "save":
            env = req.get("env") if isinstance(req.get("env"), dict) else {}
            # The cluster named is one this account reads (cluster by cluster).
            cid = str(env.get("cluster") or "")
            if self._refused_instance("clusters-read", cid, (clusters.listing_one(cid) or {}).get("name", "")):
                return None
            r = kube.save(key, env, field(req, "was"), by)
            if r.get("ok"):
                kubeview.forget(key)
                e = next((x for x in r["envs"] if x["name"] == str(env.get("name") or "").strip().lower()), {})
                db.audit(by, "deploy-env", key, {"env": e.get("name"), "cluster": e.get("cluster"), "namespace": e.get("namespace"),
                                                  "was": field(req, "was")})
                if e.get("cluster"):
                    connections.used("cluster", e["cluster"])
            return self._json(r, 200 if r.get("ok") else 400)
        if act == "remove":
            r = kube.remove(key, field(req, "name"))
            if r.get("ok"):
                kubeview.forget(key)
                db.audit(by, "deploy-env-remove", key, {"env": field(req, "name")})
            return self._json(r, 200 if r.get("ok") else 404)
        return self._json({"error": "action is save, remove, deploy or rollback"}, 400)

    def _get_kubernetes(self):
        """GET /api/kubernetes?project=&env=: what runs in one
        of the space's environments, read with its own deployer, so nothing
        outside its namespace: each workload with ready of desired, its
        version, its pods and where it answers. Deploy Read on the space."""
        name = self._project_asked()
        if not name or self._refused("deploy-read", name):
            return None
        r = kubeview.status(repos.key_of(name), self._q().get("env", [""])[0])
        return self._json(r, 200 if not r.get("error") else 502)

    def _kubernetes(self, req):
        """POST /api/kubernetes {project, env, action: restart|scale, kind,
        name, replicas}: a workload in one of the space's
        environments restarted or scaled, with its own deployer. Deploy
        Write on the space; audited."""
        name = self._space_write("deploy", req)
        if not name:
            return None
        key, act, env = repos.key_of(name), field(req, "action"), field(req, "env")
        kind, wl = field(req, "kind"), field(req, "name")
        if act == "restart":
            r = kubeview.restart(key, env, kind, wl)
        elif act == "scale":
            r = kubeview.scale(key, env, kind, wl, req.get("replicas"))
        else:
            return self._json({"error": "action is restart or scale"}, 400)
        if r.get("ok"):
            db.audit(self._principal(), f"kube-{act}", key, {"env": env, "kind": kind, "name": wl,
                                                             **({"replicas": r["replicas"]} if "replicas" in r else {})})
        return self._json(r, 200 if r.get("ok") else 400)

    def _k8s(self, req):
        """POST /api/k8s {project, action: status|logs|deploy|rollback, env,
        ref, pod, container, tail, why}: aerie k8s, from a
        session as from a person, relayed by the controller, which holds
        every credential; a session never holds a kubeconfig. status and logs
        read with the environment's deployer on Deploy Read. A session's
        deploy and rollback are under its space's Deploy to Kubernetes dial
        (deny refuses, ask puts it to the space's owner on the bell, auto
        starts it) and never past its account's Deploy Write; an environment
        marked production asks a person whatever the dial says. A person's
        are Deploy Write, as the Kubernetes view's."""
        me = self._who() or {}
        sess = me.get("session")
        name = field(req, "project") or sess or ""
        if not name:
            return self._json({"error": "which space? name one"}, 400)
        if sess and self._session_elsewhere(name, "a session reaches its own space's environments alone"):
            return None
        act, env_name = field(req, "action"), field(req, "env")
        if act in ("status", "logs"):
            if self._session_held("deploy-read", name) if sess else self._refused("deploy-read", name):
                return None
            key = repos.key_of(name)
            if act == "logs":
                try:
                    tail = int(req.get("tail") or 200)
                except (TypeError, ValueError):
                    tail = 200
                return self._result(kubeview.logs(key, env_name, field(req, "pod"), field(req, "container"), tail))
            names = [env_name] if env_name else [e["name"] for e in kube.envs(key)]
            return self._json({"envs": [{"name": n, **kubeview.status(key, n)} for n in names]})
        if act not in ("deploy", "rollback"):
            return self._json({"error": "action is status, logs, deploy or rollback"}, 400)
        if not sess:
            return self._deploy_run(req, act)
        if not registry.is_project(name):
            return self._json({"error": f"not a space: {name}"}, 400)
        key = repos.key_of(name)
        env = kube.env_of(key, env_name)
        if not env:
            return self._json({"error": f"{name}'s space has no environment called {env_name}"}, 404)
        mode = self._dialed(name, "kube", "; a person deploys from the Kubernetes view")
        if not mode:
            return None
        uid, ref = users.whose(me) or "", field(req, "ref") or "HEAD"
        if mode == "ask" or env.get("production"):
            return self._result(phone.ask_deploy(field(req, "why"), name, act, env, ref, membership.owner_of(key),
                                                 membership.owner_name(key) or "the space's owner",
                                                 asker_name=str(me.get("name") or ""), principal=self._principal(), uid=uid))
        return self._result(_session_deploy(name, act, env_name, ref, self._principal(), uid, str(me.get("name") or "")))

    def _discord_gone(self, req):
        """POST /api/discord: refused, saying why. AerieOS no longer connects
        a space's Discord server, and the command of an earlier release on a
        session's node still asks. Said to a signed-in caller or a session alone."""
        if not self._who():
            return self._json({"error": "sign in first"}, 401)
        return self._json({"error": "AerieOS no longer connects a space's Discord server"}, 410)

    def _deploy_run(self, req, act):
        """A deploy or a rollback (_deploy): queued as the asker's job, its
        tokens made for it alone, audited."""
        name = self._space_write("deploy", req)
        if not name:
            return None
        who, by = self._who(), self._principal()
        env, uid, said = field(req, "env"), users.uid_of(who) or "", (who or {}).get("name") or by
        r = (deploys.start(name, env, field(req, "ref"), by, uid, said) if act == "deploy"
             else deploys.rollback(name, env, by, uid, said))
        if r.get("ok"):
            db.audit(by, f"deploy-{act}", repos.key_of(name), {"repo": name, "env": env, "ref": field(req, "ref"),
                                                               "commit": r.get("commit"), "job": r.get("job")})
        return self._json(r, 200 if r.get("ok") else 400)

    def _get_connections(self):
        """GET /api/connections: Connected services, every
        credential the install holds for an outside service with who added
        it, its last use and its expiry, and how many people keep connections
        of their own, which are theirs alone. Read on Controller Read."""
        if self._refused("controller-read"):
            return None
        mine = {r.get("uid") for r in reach.at_rest() if r.get("uid")}
        mine |= {uid for uid in accountkeys._load() if accountkeys.forges_of(uid)}
        for n in nodes.node_list(all=True) if not NODES_DOWN else []:
            mine |= set((((n.get("reported") or {}).get("tokseal") or {}).get("sealed") or {}))
        return self._json(connections.listing() | {"people": len(mine)})

    def _connections(self, req):
        """POST /api/connections {action: forget, kind, ref}:
        a credential forgotten at once (a leak, a person gone), where its kind
        keeps it. An administrator's alone, as the connections rule says;
        adding one and changing one happen where it lives."""
        if self._refused("admin"):
            return None
        if field(req, "action") != "forget":
            return self._json({"error": "action is forget"}, 400)
        return self._json(*connections.forget(field(req, "kind"), field(req, "ref"), self._principal()))

    def _root_hooks(self, req):
        """POST /api/root-hooks {action: approve, name, sha} or {action:
        revoke, name}: a startup hook approved as it was shown, or its
        approval taken back, through the root-only helper. Controller Write."""
        if self._refused("controller"):
            return None
        r, status = roothooks.act(req)
        if status == 200:
            db.audit(self._principal(), "root-hook-" + field(req, "action"), field(req, "name"),
                     {"sha": field(req, "sha")[:12]})
        return self._json(r, status)

    def _get_storebackups(self):
        """GET /api/storebackups: the backups the controller's
        own machine copies, as recorded. An administrator's."""
        return self._json({"backups": storebackups.rows()})

    def _storebackups(self, req):
        """POST /api/storebackups: set (add or change) or
        remove a backup's record; Run now is the nodes verb storage-backup.
        An administrator's."""
        act, by = field(req, "action"), self._principal()
        if act == "set":
            r = storebackups.set_backup(req)
        elif act == "remove":
            r = storebackups.remove(field(req, "id"))
        else:
            return self._json({"error": "action is set or remove"}, 400)
        if not r.get("error"):
            db.audit(by, "storebackup-" + act, field(req, "id") or (r.get("backup") or {}).get("id", ""), {"name": (r.get("backup") or {}).get("name", "")})
            # ...told now, so Run now right after a save finds the record there.
            _own_machine_hello()
        return self._result(r)

    def _get_pack_icon(self):
        """GET /api/pack-icon?name=PACK or ?app=ID: a pack's, a shipped
        toolchain's or an app's own icon, as the image its file is and nothing else: its type
        set here and never sniffed, and a policy that runs no script and
        sandboxes it, so an SVG opened by its address is still only a
        picture. A person's to read, never a session's; ?v= is the pin, so
        an update is a new address and the old one may be kept."""
        who = self._who() or {}
        if not who:
            return self._json({"error": "a person's to read"}, 403)
        q = self._q()
        name = q.get("name", [""])[0]
        got = nasapps.icon_of(q.get("app", [""])[0]) if q.get("app") else toolpacks.icon_of(name) or toolchains.icon_of(name)
        if not got:
            return self._json({"error": "no icon"}, 404)
        body, ctype = got
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "private, max-age=86400")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox")
        self.send_header("Content-Disposition", "inline")
        self.end_headers()
        self.wfile.write(body)
        return None

    def _get_library(self):
        """GET /api/library?node=ID: everything an AerieOS installs
        or runs as one list for one node (library.rows): the toolchains and
        packs with what the node's store holds, the coding agents, the apps
        a NAS runs, the vetted catalog's offers and the companions a person
        downloads. Read as the toolchains' rows are read: for the nodes of
        the person's own projects; never a session's. Each part comes only
        to whoever its own page came to (Toolchains Read for the rows that
        install on a node, a container's grant for the apps, an
        administrator's for the catalog), so the list is what the person
        may act on."""
        who = self._who() or {}
        q = self._q()
        nid, why = self._node_asked(q.get("node", [""])[0])
        if why:
            return self._json({"error": why, "rows": []})
        on_node = bool(nid) and nid != "local" and not NODES_DOWN
        tc = toolchains.payload_for_node(nid) if on_node else toolchains.payload()
        n = nodes.node(nid) if on_node else None
        may_install = not users.may(who, "toolchains-write")
        may_apps = not users.may(who, "docker-write")
        cat = catalogindex.index(settings.get("catalog_url") or None) if may_install or may_apps else {}
        if cat.get("index"):
            _catalog_rows_refresh(cat["index"])
            _catalog_apps_refresh(cat["index"])
        # An app's row opens on its compose file (step 2), so it rides along.
        napps = [{**a, "compose": nasapps._all().get(a["id"], {}).get("compose", "")} for a in nasapps.catalog()] if may_apps else []
        # ...and an agent's on what this person added to it there (the Installed page's Yours).
        uid = users.uid_of(who)
        mine = next((x for x in plugins.of(uid) if x["node"] == nid), {}) if uid and n else {}
        # The services: the model router on this node, its status as
        # the Node settings section read it; a person who may write
        # containers may deploy it, as the nginx page's. The added packs'
        # answers here, for Configure on their cards.
        # ...and nginx and the Scanners, for whoever may write
        # containers there, as their own pages ask: each deployed or not,
        # its page what Open on Installed leads to. Each one's grant is
        # services.py's table's, asked of this node.
        # (a service nobody has proven is not offered)
        # A pack whose recipe was removed and that no node holds any more goes for good.
        if toolpacks.purge(toolchains.installed_where):
            toolchains.refresh_packs()
        own = services.rows(nid, lambda grant: not users.may_node(who, grant, nid),
                            held=proofs.held_back()) if n else []
        pack_values = {name: packconfig.get(nid, name, fields) for name, fields in toolpacks.configs().items()} if n and not users.may_node(who, "configure", nid) else {}
        # ...and this person's own, where they work on the node.
        yours_ok = bool(n) and self._works_on_node(who, nid) and bool(users.uid_of(who))
        pack_mine = {name: packconfig.get_mine(nid, name, fields, users.uid_of(who)) for name, fields in toolpacks.configs().items()
                     if packconfig.person_fields(fields)} if yours_ok else {}
        rows = library.rows(tc, napps, cat.get("index"), apps.view(), own, pack_values, pack_mine,
                            held=proofs.held_back(),
                            own_skills=skillsshipped.said())
        # A hosting-only node runs services and apps alone: what a
        # space builds with is not offered there, its counts and chips with it.
        host = bool(n) and nodes.host_only(n)
        # With no agent kept and no index read, the Coding agents say so in a line.
        agents_said = "" if host else library.agents_note([r for r in rows if r.get("kind") == "agent"], cat.get("index"))
        if host:
            rows = [r for r in rows if r.get("kind") in nodes.HOST_KINDS]
        # The page asks for one look at it: the rows narrowed, counted
        # and paged here, so it never holds the whole catalog; an entry's
        # page asks for its one row by kind:name. Asked with neither, the
        # whole list, as before.
        one = (q.get("key") or [""])[0]
        look = {}
        if one:
            # (an address kept from before a pack's row said what it is
            # names it pack:NAME: answered with the row of that name that
            # comes as a pack)
            rows = [r for r in rows if f"{r['kind']}:{r['name']}" == one] \
                or [r for r in rows if one == f"pack:{r['name']}" and (r.get("pack") or r.get("catalog")) and r["kind"] in packformat.PACKED]
            # What its Update is, for the dialog the press opens
            # (updates.plan): asked with the row, by whoever may install
            # there; the pack at a newer pin is read out to whoever may look.
            if (q.get("update") or [""])[0] == "1" and rows and may_install and (not n or not users.may_node(who, "toolchains-write", nid)):
                look["update"] = updates.plan(rows[0], nid, tc.get("name") or (n or {}).get("name") or "",
                                              may_look=not users.may(who, "curate"))
                # ...and the agreements it installs under, a person's to
                # accept by name there (a shipped coding agent has none).
                if not rows[0].get("agent"):
                    look["update"]["accept"] = toolchains.agreements([rows[0]["name"]])
        elif (q.get("view") or [""])[0] == "browse":
            arg = lambda k, d="": (q.get(k) or [d])[0][:80]  # noqa: E731
            try:
                offset, limit = int(arg("offset", "0")), int(arg("limit", "30"))
            except ValueError:
                offset, limit = 0, 30
            look = library.browse(rows, q=arg("q"), kind=arg("kind"), topic=arg("topic"), tier=arg("tier"),
                                  here=arg("all") != "1", sort=arg("sort"), offset=offset, limit=limit,
                                  kinds=nodes.HOST_KINDS if host else ("agent", "toolchain", "pack", "skills", "service", "app", "companion"))
            rows = look.pop("rows", [])
            look["topics"] = [[k, v] for k, v in packformat.TOPICS.items()]
            if (cat.get("index") or {}).get("past"):
                look["catalog_past"] = cat["index"]["past"]
        return self._json({"node": nid, "name": tc.get("name") or (n or {}).get("name") or "", "live": bool(tc.get("live", (n or {}).get("live"))),
                           "rows": rows, **look, **({"host_only": True} if host else {}),
                           "job": tc.get("job") or {"running": False}, "catalog_error": cat.get("error", ""),
                           # With no app kept and no index read, the Apps say so in a line.
                           "apps_note": library.apps_note(napps, cat.get("index")) if may_apps else "",
                           "agents_note": agents_said,
                           # Whether this node runs Docker, for an app's card.
                           "docker": bool(((n or {}).get("reported") or {}).get("docker")),
                           # Install on the node shown (asked
                           # anywhere, it was drawn on a node the install was refused on).
                           "may": {"install": not users.may_node(who, "toolchains-write", nid), "apps": may_apps,
                                   "packs": not users.may(who, "curate"),
                                   "configure": bool(n) and not users.may_node(who, "configure", nid), "yours": yours_ok},
                           "store": {"root": tc.get("root", ""), "free_mb": tc.get("free_mb"), "checked": tc.get("checked") or 0},
                           "sysdeps": tc.get("sysdeps") or {}, "cleanable": tc.get("cleanable") or [], "locked": bool(tc.get("locked")),
                           "sandbox": bool(tc.get("sandbox")), "managed": bool(tc.get("administers")) and not tc.get("locked"),
                           "catalog_repo": library.repo_of(settings.get("catalog_url") or ""),
                           "yours": {"plugins": mine.get("plugins") or [], "mcp": mine.get("mcp") or {}}})

    def _works_on_node(self, who, nid):
        """Whether this account works on a project whose node is `nid`
        (a person-scoped setting asks nothing more)."""
        if users.is_admin(who):
            return True
        for p in wssync.bound_projects(nid) or []:
            if not users.may(who, "work", p):
                return True
        return False

    def _library(self, req):
        """POST /api/library: a card's Configure, Install and Remove
        for a service (the model router, router.py's own verbs, docker-write
        as the nginx page), the router's models, spend and Ollama's pulls,
        and Configure for an added pack with a config block (packconfig,
        an administrator's, as the pack is); never a session's."""
        who = self._who() or {}
        act, nid, pack = field(req, "action"), field(req, "node"), field(req, "pack")
        if not nid or not nodes.node(nid):
            return self._json({"error": "which node?"}, 400)
        by = who.get("name") or ""
        # The service this pack is (services.py), or "": a service with a
        # page of its own is installed and removed here and no more; the
        # router, set on its card, has the branch under it. Each branch
        # names its own gate, which docs/api.md is written from.
        kind = services.of_pack(pack)
        if kind and kind != "router":
            # Every service but the router is installed and removed here and
            # no more: nginx's and the Scanners', what their pages'
            # Deploy and Remove do, and k3s's, which has nothing to set;
            # a service's, so Configure on the node, as the router's
            # branch below asks.
            if self._refused_on_node("configure", nid):
                return None
            if act not in ("install", "remove"):
                return self._json({"error": f"{pack} is installed and removed here; the rest is on its own page"}, 400)
            r = services.install(kind, nid, by) if act == "install" else services.remove(kind, nid, by)
            if not r.get("error"):
                db.audit(f"user:{by}", f"{pack}-{act}", nid, {})
            return self._result(r)
        if kind == "router":
            # Configure on this node: its settings, its deploy and
            # removal; the router's containers are this node's.
            if self._refused_on_node("configure", nid):
                return
            gpu = bool(((nodes.node(nid) or {}).get("reported") or {}).get("gpu_card"))
            if act == "configure":
                v = req.get("values") if isinstance(req.get("values"), dict) else {}
                r = router.set_keys(nid, {"providers": {pid: v.get(pid) for pid in router.PROVIDERS if pid in v},
                                          **({"custom": v["custom"]} if isinstance(v.get("custom"), list) else {}),
                                          **({"ollama": v.get("ollama") is True} if "ollama" in v else {})})
                if not r.get("error"):
                    _router_keys_said(nid, {pid: v.get(pid) for pid in router.PROVIDERS if pid in v}, v.get("custom"), by)
                if not r.get("error") and isinstance(v.get("projects"), list):
                    have = set(router.status(nid).get("projects") or [])
                    want = {str(p) for p in v["projects"]}
                    for p in sorted(want - have):
                        r = router.allow(nid, p, by)
                        if r.get("error"):
                            break
                    for p in sorted(have - want):
                        rr = router.disallow(nid, p)
                        if rr.get("error"):
                            r = rr
                            break
                if not r.get("error") and router.record(nid).get("deployed"):
                    r = router.apply(nid, containers, devactions, devapp, gpu) | {"saved": True}
            elif act == "install":
                r = services.install(kind, nid, by)
            elif act == "remove":
                r = services.remove(kind, nid, by)
            elif act == "ollama-pull":
                r = router.ollama_pull(nid, field(req, "model"), by)
            elif act == "ollama-remove":
                r = router.ollama_remove(nid, field(req, "model"), by)
            elif act == "models":
                r = router.refresh_models(nid)
            elif act == "spend":
                r = {"ok": True, "spend": router.refresh_spend(nid)}
            else:
                return self._json({"error": f"unknown action {act!r}"}, 400)
            if not r.get("error"):
                db.audit(f"user:{by}", f"router-{act}", nid, {})
            return self._result(r)
        fields = toolpacks.configs().get(pack)
        # A person's own answers: theirs on a node whose
        # projects they work on, no Configure grant asked.
        if field(req, "scope") == "person":
            if not fields or act != "configure":
                return self._json({"error": f"{pack or 'nothing'} asks nothing of each person"}, 400)
            if not self._works_on_node(who, nid):
                return self._json({"error": "your own settings here are for whoever works on this node's spaces"}, 403)
            r = packconfig.set_mine(nid, pack, fields, req.get("values"), users.uid_of(who))
            return self._result(r)
        if self._refused_on_node("configure", nid):
            return
        if not fields:
            return self._json({"error": f"{pack or 'nothing'} is not an added pack that asks for anything"}, 400)
        if act != "configure":
            return self._json({"error": "a pack's card takes configure"}, 400)
        r = packconfig.set_values(nid, pack, fields, req.get("values"))
        if not r.get("error"):
            db.audit(f"user:{by}", "pack-configure", nid, {"pack": pack})
        return self._result(r)

    def _get_catalog(self):
        """GET /api/catalog[?fresh=1]: the vetted catalog's
        index as kept (fetched again when older than an hour, or on fresh),
        verified against the key this install ships; with the reason when
        the newest could not be taken. For whoever may install toolchains;
        never a session's."""
        who = self._who() or {}
        q = self._q()
        # A search of it: what aerie tool search answers a
        # session with, and anyone signed in: names, what each is, tier and
        # platforms, never an address or a commit; each word must be found.
        if self.path.split("?")[0].rstrip("/") == "/api/catalog/search":
            idx = catalogindex.index(settings.get("catalog_url") or None)
            words = [w for w in str((q.get("q") or [""])[0]).lower().split() if w][:8]
            # Added here is said of a pack kept here, never of a toolchain
            # AerieOS ships, which is no pack to add whatever is kept under
            # its name.
            have = set(toolpacks.packs()) - toolchains.shipped_names()
            rows = [{"name": e["name"], "kind": packformat.kind_of(e), "tier": e.get("tier"), "about": e.get("about", ""),
                     "platforms": e.get("platforms") or [], "added": e["name"] in have}
                    for e in packformat.taken(idx.get("index"))
                    if not e.get("withdrawn") and all(w in f"{e['name']} {e.get('about', '')}".lower() for w in words)]
            return self._json({"packs": rows[:50], "more": max(0, len(rows) - 50), "error": idx.get("error", "")})
        if who.get("session"):
            return self._json({"error": "the catalog is a person's to read here; aerie tool search is a session's way"}, 403)
        if self._refused("toolchains-write"):
            return
        r = catalogindex.index(settings.get("catalog_url") or None, fresh=(q.get("fresh") or [""])[0] == "1")
        # Its entries as this build takes them: the page looks at and adds
        # the pin it is handed, which is the one this build reads.
        idx = {**r["index"], "packs": packformat.taken(r["index"])} if r.get("index") else r.get("index")
        return self._json({"index": idx, "error": r.get("error", ""), "url": settings.get("catalog_url")})

    def _get_nasapps(self):
        """GET /api/nasapps: the catalog of ready apps the New
        container dialog offers, each with what it is and the blanks it
        takes. For whoever may make a container; never a session's."""
        if self._refused("docker-write"):
            return
        # ...and the folders a folder field suggests on the node picked:
        # its pools, shares and disks under /mnt or /srv, as the Files page
        # lists its places.
        q = self._q()
        nid, why = self._node_asked(q.get("node", [""])[0]) if q.get("node") else ("", "")
        n = nodes.node(nid) if nid and nid != "local" and not why and not NODES_DOWN else None
        roots = [r for r in fileexplorer.roots(n) if nasapps.PATH_RE.fullmatch(r["path"])] if n else []
        # ...and the model routers a router field can be given a key at,
        # and the names and the node's ports the containers already
        # made hold, so another of the same app is offered its own.
        # ...and, on the controller's own machine, the account its shares'
        # folders are, which an app is offered to run as there: the node's
        # own accounts are no person's, and 1000 may be nobody at all.
        ids = ((n or {}).get("reported") or {}).get("share_ids") if n and nodes.own_machine(n) else None
        apps_now = nasapps.catalog()
        return self._json({"apps": apps_now, "roots": roots, "routers": router.routers(),
                           "runs_as": f"{ids[0]}:{ids[1]}" if ids else "",
                           # ...and the settings an app's container was
                           # removed with, where its name is free again.
                           "kept": containers.kept_settings(a.get("id", "") for a in apps_now),
                           "taken": containers.apps_held(nid if nid and not why else "")})

    def _nasapps(self, req):
        """POST /api/nasapps: one app's compose and environment
        with its blanks filled (its data folder, its media folder, the user
        it runs as, the time zone, its port), for the dialog to show before
        Create makes it as any container. An app of a person's own is
        looked at and kept here too: a pasted compose (preview, add, source,
        remove), or an app's folder at a repository's address (look,
        add-address, with heads asking each such repository for its newest
        commit and pointer-of answering a kept one's pointer file)."""
        who = self._who() or {}
        if self._refused("docker-write"):
            return
        # An app of a person's own: looked at (preview), kept
        # (add), read back for Edit (source) and dropped (remove); an
        # administrator's, as a tool pack is, since every person's New
        # container then offers it.
        action = field(req, "action")
        # An app the vetted catalog offers: kept from its pin
        # in the signed index, never from what the page sends, so whoever
        # may make containers takes it; New container then offers it.
        if action == "add-catalog":
            entry = catalogindex.named(catalogindex.index(settings.get("catalog_url") or None).get("index"), field(req, "app"), kind="app")
            r = nasapps.add_catalog(entry, by=who.get("name") or "", fetch=toolpacks.fetch_folder)
            return self._result(r)
        if action in ("preview", "add", "source", "remove", "look", "add-address", "heads", "pointer-of"):
            if self._refused("curate"):
                return
            if action == "preview":
                r = nasapps.check(req.get("compose"))
            elif action == "look":
                r = nasapps.look(field(req, "url"), field(req, "commit"), field(req, "path"),
                                 against=toolpacks.pointer_against(req.get("pointer"), field(req, "url"), field(req, "commit"), field(req, "path")))
            elif action == "add-address":
                r = nasapps.add_address(field(req, "url"), field(req, "commit"), field(req, "path"), by=who.get("name") or "")
            elif action == "heads":
                r = nasapps.heads()
            elif action == "pointer-of":
                r = nasapps.pointer_of(field(req, "app"))
            elif action == "add":
                r = nasapps.add(field(req, "app"), field(req, "name"), field(req, "what"), req.get("port"), req.get("compose"),
                                by=who.get("name") or "", replace=bool(req.get("replace")))
            elif action == "source":
                r = nasapps.source(field(req, "app"))
            else:
                r = nasapps.remove(field(req, "app"))
            # No revision token: the Library and New container read the
            # catalog again on their next open, and the page that added
            # it reads at once.
            return self._result(r)
        # An app's environment is made as its container is
        # (/api/container's create, from its panel's values), never here.
        return self._json({"error": f"unknown action: {action or 'none'}"}, 400)

    def _get_extmounts(self):
        """GET /api/extmounts: the other disks and shares the
        controller's own machine mounts, as recorded, never a password.
        An administrator's."""
        return self._json({"mounts": extmounts.rows()})

    def _extmounts(self, req):
        """POST /api/extmounts: set (add or change), remove,
        or on and off (Eject is off: the agent unmounts within a minute).
        An administrator's; the own machine's agent follows at its hello."""
        act, by = field(req, "action"), self._principal()
        if act == "set":
            r = extmounts.set_mount(req)
        elif act == "remove":
            r = extmounts.remove(field(req, "id"))
        elif act in ("on", "off"):
            r = extmounts.turn(field(req, "id"), act == "on")
        else:
            return self._json({"error": "action is set, remove, on or off"}, 400)
        if not r.get("error"):
            db.audit(by, "extmount-" + act, field(req, "id") or (r.get("mount") or {}).get("id", ""), {"name": (r.get("mount") or {}).get("name", "")})
            # The machine is told now: its agent takes the record with a
            # hello, and one it was not asked for comes minutes later,
            # where the page says within a minute.
            _own_machine_hello()
            # ...and an SMB share is mounted by a part of Shares that a
            # machine set up by an earlier release lacks: Shares' install
            # run again brings it and changes nothing else, so nobody has
            # to know. A machine without Shares is told on the mount's row.
            if act == "set" and (r.get("mount") or {}).get("kind") == "smb" and not NODES_DOWN:
                for n in nodes.node_list():
                    if nodes.own_machine(n) and (((n.get("reported") or {}).get("features") or {}).get("shares") or {}).get("installed"):
                        nodes.node_feature(by, n["id"], "shares", "install")
        return self._result(r)

    def _get_storage(self):
        """The Storage page (storage.view): every node this account
        holds the Storage area on, what its disks hold, by project where
        the account sees the project and as one line otherwise. Never a
        session's: a session reads its node with aerie node busy."""
        who = self._who() or {}
        if NODES_DOWN:
            return self._nodes_down()
        payload, status = storage.view(nodes.node_list(), who, is_admin=users.is_admin,
                                       nodes_for=roles.nodes_for, may_see=users.may_see,
                                       level_of=roles.level_of)
        # The own machine's snapshot schedules, the Schedules
        # page's rows the Storage page makes and lists beside its pools.
        names = users.smb_names()
        have = None
        for row in payload.get("nodes") or []:
            if row.get("own"):
                row["snapshot_schedules"] = schedules.snapshot_schedules(row["node"])
                # A share's users as people, and who may be named.
                if have is None:
                    have = {x["user"] for x in users.smb_users()}
                for sh in row.get("shares") or []:
                    sm = sh.get("smb") or {}
                    sh["accounts"] = [names.get(u, u) for u in sm.get("users") or []]
                    sh["readers"] = [names.get(u, u) for u in sm.get("readers") or []]
                    # ...and who is named with no share password yet:
                    # it is made from their password as they next sign in.
                    sh["waiting"] = [names[u] for u in [*(sm.get("users") or []), *(sm.get("readers") or [])] if u in names and u not in have]
                if users.is_admin(who):
                    row["extmounts"] = extmounts.rows()
                    row["backups"] = storebackups.rows()
                    row["key_modes"] = poolkeys.modes()
                    row["accounts"] = sorted(names.values(), key=str.lower)
                    row["roles"] = sorted({r for u in users.all_users() for r in u.get("roles") or [] if not r.startswith("Owner of ")})
        return self._json(payload, status)

    def _get_history(self):
        """GET /api/history?node=ID&span=6h|day|week|month: the
        controller's own machine's CPU, memory, network, disk I/O and
        temperatures over the span, at the resolution kept for it (five
        minutes for a day, an hour for a month). Read on the Nodes area;
        never a session's. A read of the Nodes page's, Nodes Read on that
        node (it asked to choose a space's node, Nodes Write)."""
        q = self._q()
        nid, span = (q.get("node") or [""])[0], (q.get("span") or ["day"])[0]
        if nid and self._refused_on_node("nodes-read", nid):
            return
        n = nodes.node(nid) if nid else None
        if not n or not nodes.own_machine(n):
            return self._json({"error": "the reporting is the controller's own machine's: name its node"}, 400)
        return self._json(history.points(nid, span))

    def _storage(self, req):
        """Measure now on the Storage page: a node's disks walked at once
        (nodes.node_storage_measure). Write on Storage for that node."""
        who = self._who() or {}
        nid = field(req, "node")
        if not nid or not nodes.node(nid):
            return self._json({"error": "which node?"}, 400)
        if not users.is_admin(who) and roles.level_of(who, "storage", node=nid) != "write":
            return self._json({"error": "measuring a node's disks again is Write on Storage"}, 403)
        return self._result(nodes.node_storage_measure(self._principal(), nid))

    def _get_nginx(self):
        """The nginx page (nginxproxy.view): every node's nginx, for an
        account that may read the Nodes page; never a session's."""
        who = self._who() or {}
        if (why := self._services_read_why(who)):
            return self._json({"error": why}, 403)
        view = nginxproxy.view(devapp, devactions.state)
        # The nodes this account reads a service on, each saying whether its
        # controls are this account's.
        rows = []
        for row in view.get("nodes") or []:
            if (lvl := self._service_may(who, row.get("node") or "")):
                rows.append({**row, "may": lvl})
        return self._json({**view, "nodes": rows})

    def _get_router(self):
        """GET /api/router?node=ID: a node's model router (router.status)
        and the projects it may be offered to, for an account that reads the
        Nodes page, on that node; never a session's. The spaces it may be
        offered to are the ones the asker sees
        (an unnamed action let any space's owner read every space's name)."""
        q = self._q()
        nid = q.get("node", [""])[0]
        if not nid or not nodes.node(nid):
            return self._json({"error": "which node?"}, 400)
        who = self._who() or {}
        if not (lvl := self._service_may(who, nid)):
            return self._json({"error": "your roles give no Configure or Nodes Read on this node"}, 403)
        return self._json({**router.status(nid), "may": lvl,
                           "providers_known": {k: v["label"] for k, v in router.PROVIDERS.items()},
                           "all_projects": sorted(p for p in prefs.all_projects(WORKSPACE) if users.may_see(who, p)),
                           "gpu": bool(((nodes.node(nid) or {}).get("reported") or {}).get("gpu_card"))})

    def _get_router_key(self):
        """GET /api/router-key?project=NAME: the router address and the
        project's own key, for a session of that project at its start
        (bb-tty's launcher) or a person who may work on it; {} where no
        router allows the project."""
        if not (name := self._project_asked()):
            return
        if self._session_elsewhere(name, "a session is handed its own space's key"):
            return None
        # ...and only to one who may work on it, as said
        # (seeing the space was enough), a session's account included.
        if self._refused("work", name):
            return
        got = router.for_project(name)
        if got:
            got["models"] = router.models_for(name)
        return self._json(got)

    def _router(self, req):
        """POST /api/router: a node's model router (router.py): its keys and
        endpoints saved, Deploy, Save and Remove as a written container's
        compose jobs, Ollama's models pulled and removed, a project allowed
        or not, the models and the spend read; Configure on its node, as
        a service is (the areas' sentence), and never a session's."""
        act, nid = field(req, "action"), field(req, "node")
        if not nid or not nodes.node(nid):
            return self._json({"error": "which node?"}, 400)
        if self._refused_on_node("configure", nid):
            return
        by = (self._who() or {}).get("name") or ""
        gpu = bool(((nodes.node(nid) or {}).get("reported") or {}).get("gpu_card"))
        if act == "set":
            r = router.set_keys(nid, req)
            if not r.get("error"):
                _router_keys_said(nid, req.get("providers"), req.get("custom"), by)
            if not r.get("error") and router.record(nid).get("deployed"):
                r = router.apply(nid, containers, devactions, devapp, gpu) | {"saved": True}
        elif act == "deploy":
            r = router.deploy(nid, containers, devactions, devapp, gpu)
        elif act == "remove":
            r = router.remove(nid, devactions, devapp)
        elif act == "allow":
            r = router.allow(nid, field(req, "project"), by)
        elif act == "disallow":
            r = router.disallow(nid, field(req, "project"))
        elif act == "ollama-pull":
            r = router.ollama_pull(nid, field(req, "model"), by)
        elif act == "ollama-remove":
            r = router.ollama_remove(nid, field(req, "model"), by)
        elif act == "models":
            r = router.refresh_models(nid)
        elif act == "spend":
            r = {"ok": True, "spend": router.refresh_spend(nid)}
        else:
            return self._json({"error": f"unknown action {act!r}"}, 400)
        if not r.get("error"):
            db.audit(f"user:{by}", f"router-{act}", nid, {"project": field(req, "project")} if act in ("allow", "disallow") else {})
        return self._result(r)

    def _get_scanners(self):
        """The Scanners page (scanners.view): every node's scanners, the
        schedule, the versions and what nothing covers, for an account that
        reads a node's services (_service_may); never a session's. Each
        node's row says whether its controls are this account's, and
        may_all whether the page-wide ones are (every node's)."""
        who = self._who() or {}
        if (why := self._services_read_why(who)):
            return self._json({"error": why}, 403)
        view = scanners.view()
        rows = []
        for row in view.get("nodes") or []:
            if (lvl := self._service_may(who, row.get("node") or "")):
                rows.append({**row, "may": lvl})
        return self._json({**view, "nodes": rows, "may_all": not users.may_instance(who, "configure", "")})

    def _scanners(self, req):
        """Deploy, update, remove, run now, the schedule and a version check
        (scanners.py): compose and scan jobs on a node, a service's, so
        Configure on that node, or on every node for what reaches them all
        (deploy-all, a run with no node, the schedule); never a session's."""
        act, nid = field(req, "action"), field(req, "node")
        if self._refused_on_node("configure", nid if act not in ("deploy-all", "schedule") else ""):
            return
        by = (self._who() or {}).get("name") or ""
        if act == "deploy-all":
            r = scanners.deploy_all(by)
        elif act == "run":
            r = scanners.run_now(by, nid)
        elif act == "schedule":
            r = scanners.set_schedule(on=req.get("on") if "on" in req else None,
                                      cron=req.get("cron") if "cron" in req else None)
        elif not nid or not nodes.node(nid):
            return self._json({"error": "which node?"}, 400)
        elif act == "deploy":
            r = scanners.deploy(nid, by)
        elif act == "update":
            r = scanners.update(nid, by)
        elif act == "remove":
            r = scanners.remove(nid, by)
        else:
            return self._json({"error": f"unknown action {act!r}"}, 400)
        if not r.get("error"):
            db.audit(f"user:{by}", f"scanners-{act}", nid or "all", {})
        return self._result(r)

    def _nginx(self, req):
        """Deploy, save, certificate, remove, check and update on one node's
        nginx (nginxproxy.py): writing a compose file and building it on a
        node, a service's, so Configure on that node; never a
        session's. Check reads the registry now; update pins the newest
        line on the node and rebuilds."""
        act, nid = field(req, "action"), field(req, "node")
        if self._refused_on_node("configure", nid):
            return
        if not nid or not nodes.node(nid):
            return self._json({"error": "which node?"}, 400)
        # A node's hostnames are its own, as its routes are.
        if act == "host-add":
            return self._result(nginxproxy.add_hostname(nid, field(req, "name")))
        if act == "host-remove":
            return self._result(nginxproxy.remove_hostname(nid, field(req, "name")))
        if act == "deploy":
            r = nginxproxy.deploy(nid, containers, devactions, devapp)
        elif act == "route-add":
            # From a container's row on the Docker tab: a port of the
            # container and the certificate the route serves under.
            r = nginxproxy.add_route(nid, req.get("port"), field(req, "cert"), containers, devactions, devapp,
                                     host=field(req, "host"))
        elif act == "save":
            r = nginxproxy.save_routes(nid, req.get("routes"))
            # The routes as kept go back with the answer, so the row says
            # the saved port at once rather than after a read.
            kept = {"routes": r["routes"]} if isinstance(r.get("routes"), list) else {}
            # The certificate pasted is the node's default, or one
            # hostname's own when cert_for names it.
            saved = {}
            # A pair pasted is kept under the key its names say, or the one
            # cert_for names; drop_cert names the key to take off.
            if not r.get("error") and isinstance(req.get("cert"), str) and req.get("cert").strip():
                r = nginxproxy.set_cert(nid, req.get("cert"), req.get("key"), field(req, "cert_for"))
                if not r.get("error"):
                    saved = {"host": r.get("host", "")}
            drop = req.get("drop_cert")
            if not r.get("error") and drop:
                r = nginxproxy.drop_cert(nid, drop if isinstance(drop, str) else field(req, "cert_for"))
            if not r.get("error"):
                r = nginxproxy.apply(nid, containers, devactions, devapp) | saved | kept
        elif act == "remove":
            r = nginxproxy.remove(nid, devactions, devapp)
        elif act == "update":
            r = nginxproxy.update(nid, containers, devactions, devapp)
        elif act == "acme":
            # A certificate from Let's Encrypt, asked for in the
            # background; the page follows it on the node's row.
            r = nginxproxy.acme_request(nid, field(req, "host"), field(req, "method"), field(req, "email"),
                                        containers, devactions, devapp)
        else:
            return self._json({"error": f"unknown action: {act}"}, 400)
        return self._result(r)

    def _images(self, req):
        """Check for updates on the Containers page (imagecheck.py): every
        container's registry images on one node, or all, asked now. A
        person's, under docker-write, since what it leads to is an Update."""
        if self._refused("docker-write"):
            return
        if field(req, "action") != "check":
            return self._json({"error": "unknown action"}, 400)
        nid = field(req, "node")
        if nid and not nodes.node(nid):
            return self._json({"error": "which node?"}, 400)
        return self._result(imagecheck.check(nid or None))

    def _get_help(self):
        """GET /api/help: the docs on the Help page (helpdocs.py): the
        listing, ?doc=NAME one of them, ?q=WORDS a search across them. Any
        account and any session: they are the docs the image ships."""
        q = self._q()
        if "q" in q:
            return self._json(*helpdocs.search((q.get("q") or [""])[0]))
        if "doc" in q:
            return self._json(*helpdocs.read((q.get("doc") or [""])[0]))
        return self._json(*helpdocs.listing())

    def _get_skills(self):
        """GET /api/skills: the agent skills AerieOS ships, each with what it
        is for (skillsshipped.said); ?name=NAME one of them whole, as a
        session's agent reads it. Any account: they are files of the image.
        ?pack=PACK&name=NAME&node=ID one skill of a pack installed on that
        node, read there, for an account that reads the node's Library."""
        q = self._q()
        if "pack" in q:
            # One skill of a pack installed on a node, read there by its
            # agent (fileexplorer.skill_text): for an account that reads
            # that node's Library, and only a skill the kept pack lists.
            nid, why = self._node_asked(q.get("node", [""])[0])
            if why or not nid or nid == "local":
                return self._json({"error": why or "a pack's skill is read on the node it is installed on"}, 403 if why else 400)
            pack, name = (q.get("pack") or [""])[0], (q.get("name") or [""])[0]
            rec = toolpacks.packs().get(pack)
            path = next((k.get("path") for k in ((rec or {}).get("manifest") or {}).get("skills") or []
                         if isinstance(k, dict) and k.get("name") == name and isinstance(k.get("path"), str)), None)
            if not path:
                return self._json({"error": "no pack kept here lists a skill of that name"}, 404)
            got, status = fileexplorer.skill_text(nid, pack, path)
            return self._json({"name": name, **got}, status)
        if "name" in q:
            name = (q.get("name") or [""])[0]
            got = skillsshipped.text(name)
            if got is None:
                return self._json({"error": "AerieOS ships no skill of that name"}, 404)
            return self._json({"name": name, "text": got})
        return self._json({"skills": skillsshipped.said()})

    def _get_notices(self):
        """GET /api/notices: notices.listing, this account's own.
        A session has none: what a page said is a person's."""
        who = self._who() or {}
        return self._json(*notices.listing(users.uid_of(who)))

    def _notices(self, req):
        """Delete or clear an account's own history: notices.act. No grant;
        a session has none."""
        return self._json(*notices.act(users.uid_of(self._who() or {}), req))

    def _job_follow(self, req):
        """A job this account started from the page, followed to its end for
        its history (troubles.follow): one it may read. Asked again with no
        label once the page has seen it end, so it is written then and not
        at the next minute."""
        if NODES_DOWN:
            return self._nodes_down()
        uid, jid = users.uid_of(self._who() or {}), field(req, "job")
        mine, system = self._jobs_scope()
        body, code = nodes.jobs_view(jid, {}, mine, system, self._jobs_hidden()) if jid else ({"error": "no such job"}, 404)
        if code != 200:
            # Not this account's to read, or gone: a plain answer, since the
            # page asks for every job it starts and the pop-up says the rest.
            return self._json({"followed": False, "why": body.get("error") or ""})
        if field(req, "label"):
            # The reason a job of the node's own failed for is its reader's
            # through a redaction, which the history has not got.
            troubles.follow(uid, jid, field(req, "label"), plain=mine is None or nodes._job_mine(nodes.job(jid, with_log=False) or {}, mine))
        _jobs_past(uid)
        return self._json({"followed": True})

    def _bell(self, req):
        """Put a bell note away for this account, bring every one back
        (bellseen.py), or resume a session an outage held. The
        account's own, so no grant; a session has no bell."""
        who = self._who() or {}
        uid = users.uid_of(who)
        if field(req, "action") == "restore":
            # One entry of the history's, by what it put away, or everything.
            keys = req.get("keys") if isinstance(req.get("keys"), list) else None
            return self._json(*bellseen.restore(uid, keys))
        if field(req, "action") == "resume":
            return self._json(*_resume_held(who, field(req, "node"), field(req, "session"), field(req, "project"),
                                            field(req, "agent"), field(req, "slot")))
        body, code = bellseen.dismiss(uid, req.get("keys"))
        if code == 200:
            # ...and onto the history, where it can be brought back. Read
            # with nothing put away, so the row dismissed is still among them.
            due = _two_factor_due(who, every=True)
            troubles.put_away(uid, [*bellseen.filter_rows("", _attention_rows(who))[0], *([due] if due else [])], req.get("keys"), registry.label)
        return self._json(body, code)

    def _layout(self, req):
        """Store this account's open tabs: layout.save_tabs."""
        return self._json(*layout.save_tabs(users.uid_of(self._who()), req))

    def _lock(self, req):
        """Lock or unlock a project, never a session's. Its owner's
        lock holds everybody else; an administrator's holds its owner too
        (projects.locked_out, bb-tty's is_locked). Locking ends every
        session it holds out, here and on every node: all of them under an
        administrator's, all but the owner's under the owner's. Named in the
        answer, so the page can say what went.

        What it does NOT claim: a session in ANOTHER project still reaches this
        directory through Bash. The file tools are denied on every sibling
        already, and that is the whole of the guarantee here too.
        """
        name, on = req.get("name", ""), bool(req.get("locked"))
        if self._not_card(name):
            return None
        name = repos.key_of(name)
        me = self._who()
        owner = membership.owner_of(name)
        uid = "" if not me else users.uid_of(me)
        admin = bool(uid) and users.is_admin(me)
        if not lock_may(name, uid, admin, projects.load_locks().get(name)):
            return self._json({"error": "an administrator locked it, and an administrator unlocks it"
                                        if projects.load_locks().get(name, {}).get("admin")
                                        else "the space's owner or an administrator locks it, and "
                                             "the one who locked it unlocks it"}, 403)
        # An administrator who is not its owner locks it against its owner
        # too; its owner's lock leaves the owner in.
        held = admin and uid != owner
        body, code = projects.lock_verb(name, on, by=uid, admin=held)
        if on and code == 200:
            # Every session it holds out ends: under
            # an administrator's lock all of them, under its owner's all but
            # the owner's.
            bb_owner = users.uid_of(users.get(users.owner_name() or "")) if users.owner_name() else ""
            # Every repository's in the project.
            want = set()
            for m in repos.expand([name]) or [name]:
                want |= set(agent_sessions(m))
            ended = []
            for s in [x for x in tmux_sessions() if tmux_base(x["name"]) in want] \
                    + [x for x in node_tmux_sessions() if tmux_base(x["name"]) in want]:
                if not held and (tmux_owner(s["name"]) or bb_owner) == owner:
                    continue
                r = end_session(s["name"], str(s.get("node_id") or ""))
                if not r.get("error") and not r.get("gone") and s["name"] not in ended:
                    ended.append(s["name"])
            body = dict(body) | {"ended": ended}
        return self._json(body, code)

    def _end_agents_on(self, names):
        """End every agent session on these projects, here and on every
        node; the names of the ones that went."""
        want = set()
        for n in names:
            want |= set(agent_sessions(n))
        ended = []
        for s in [x for x in tmux_sessions() if tmux_base(x["name"]) in want] \
                + [x for x in node_tmux_sessions() if tmux_base(x["name"]) in want]:
            r = end_session(s["name"], str(s.get("node_id") or ""))
            if not r.get("error") and not r.get("gone") and s["name"] not in ended:
                ended.append(s["name"])
        return ended

    def _running_on(self, keys):
        """The coding agents' sessions running now on these projects'
        repositories, here and on every node, by name."""
        want = set()
        for k in keys:
            for m in repos.expand([k]):
                want |= set(agent_sessions(m))
        return [x["name"] for x in tmux_sessions() + node_tmux_sessions() if tmux_base(x["name"]) in want]

    def _repos(self, req):
        """Projects and their repositories: create (a project with a
        name and nothing in it), rename, move (a repository into another
        project) with move-check (what it changes, asked first: the nodes,
        containers and VMs it touches and who loses it), delete (a project
        with no repository left, what was given to it left to no project)
        and owned (what a delete would leave with no project). A person's,
        never a session's."""
        me = self._who()
        if not me:
            return self._json({"error": "a person makes and changes spaces, never a session"}, 403)
        act = field(req, "action")
        admin = users.is_admin(me)
        mine = lambda n: admin or membership.may_manage(me, n)          # noqa: E731
        if act == "create":
            if self._refused("create"):
                return None
            got = repos.create(field(req, "name"))
            if got.get("error"):
                return self._json(got, 400)
            if users.uid_of(me):
                users.take_on(me["name"], got["key"])
                membership.on_create(got["key"], me["name"])
            # New space on the Spaces page asks a name alone, so the only
            # node there is becomes the space's as it is made: left with none,
            # the first card of a new install said to go and pick the one it
            # had. Where there are several the person picks. Given as the
            # dialog that asks for a node gives it (create_from_dialog), the
            # account read again: the space went on its list just now.
            nid, limited = "" if NODES_DOWN else nodes.only_node(), roles.nodes_for(me, "newprojects", "write")
            if nid and (nid in limited if limited is not None else not users.may(self._who(), "node", got["key"])):
                bad = prefs.set_prefs(got["key"], workspace=WORKSPACE, node=nid).get("error")
                if bad:
                    got = dict(got, note=f"{got['name']} is made; its node is not set: {bad}")
            return self._json(got)
        if act == "rename":
            key = field(req, "key")
            if self._not_space(key):
                return None
            if not mine(key):
                return self._json({"error": "the space's owner or an administrator renames it"}, 403)
            return self._result(registry.set_name(key, field(req, "to")))
        if act == "delete":
            key = field(req, "key")
            if self._not_space(key):
                return None
            if not mine(key):
                return self._json({"error": "the space's owner or an administrator deletes it"}, 403)
            got = repos.delete(key)
            if got.get("ok"):
                membership.forget_project(key)
                prefs.forget(key)
                schedules.space_forget(key)
                # What was given to it keeps running, given to no project.
                got = dict(got, unassigned=devapp.unassign(key))
            return self._result(got, 409)
        # What a delete would leave with no project, for its dialog to say:
        # the containers given to a project or a repository, and a
        # repository's VMs.
        if act == "owned":
            name = field(req, "name")
            if not (registry.is_repos(name) or registry.is_project(name)) or not users.may_see(me, name):
                return self._json({"error": f"not a space: {name}"}, 400)
            return self._json({"containers": devapp.owned_by(name), "vms": sorted(v.get("name") or "" for v in vms.view([name]))})
        if act in ("move", "move-check"):
            name, to = field(req, "name"), field(req, "to")
            if self._not_project(name):
                return None
            if self._not_space(to):
                return None
            was = repos.project_of(name)
            if not all(users.may_work(me, k) for k in (to, was or name)) or not (mine(to) and mine(was or name)):
                return self._json({"error": "the owner of both spaces, or an administrator, moves a repository "
                                            "between them"}, 403)
            for k in (to, was or name):
                if (bad := projects.locked_out(k, users.uid_of(me))):
                    return self._json(bad, 403)
            # The check before the move: what it changes,
            # asked before it is done, with the nodes to bring along.
            if act == "move-check":
                return self._json(self._move_plan(me, name, to, was))
            # Not from under a session: one working
            # across the project would lose a tree, one in the other gain one.
            busy = self._running_on([k for k in (was, to) if k])
            if busy:
                return self._json({"error": f"{', '.join(busy)} running on {registry.label(was) if was else ''}"
                                            f"{' or ' if was else ''}{registry.label(to)}: end "
                                            f"{'it' if len(busy) == 1 else 'them'} first, then move it"}, 409)
            # The nodes the person ticked to bring along, as the check offered
            # them: no other node, and only a node this account may set.
            plan = self._move_plan(me, name, to, was)
            offered = {n["id"]: n["as"] for n in plan["nodes"] if not n["have"]}
            add = [str(x) for x in (req.get("add_nodes") or []) if str(x) in offered]
            # ...each one asked of (Nodes Write on any node passed).
            if self._refused_nodes(add):
                return
            got = repos.move(name, to)
            if got.get("error"):
                return self._json(got, 400)
            readers = prefs.regrant(to, [name])
            if add:
                dst = prefs.get(to)
                hosts = list(dst.get("hosts") or []) + [n for n in add if offered[n] == "hosts"]
                nodes_ = list(dst.get("nodes") or []) + [n for n in add if offered[n] != "hosts"]
                prefs.set_prefs(to, nodes=nodes_, hosts=hosts)
            # Each container as the person left its box (the operator, 26
            # Oct): ticked, the project it goes to has it; unticked, the one
            # it leaves keeps it. One on a node the project it goes to has not
            # got, even now, stays where it can be reached.
            give = {str(x) for x in (req.get("give") or [])}
            reach = set(add) | {n["id"] for n in plan["nodes"] if n["have"]} | {prefs.get(to).get("node") or ""}
            kept, given, why = [], [], []
            for t in plan["things"]:
                if t["kind"] != "container":
                    continue
                p, _, inst = t["key"].partition("|")
                want = t["key"] in give and (t["reach"] or t["node"] in reach)
                if want == t["goes"]:
                    continue
                r = devapp.set_owner(p, inst, name if want else was)
                if r.get("error"):
                    why.append(f"{t['name']}: {r['error']}")
                else:
                    (given if want else kept).append(t["name"])
            return self._json(dict(got, name=name, project=registry.label(to), added=add, given=given, kept=kept,
                                   owner_errors=why, readers=[registry.label(r) for r in readers]))
        return self._json({"error": "action is create, rename, move, move-check, delete or owned"}, 400)

    def _move_plan(self, me, name, to, was):
        """What moving the repository `name` from its project `was` into `to`
        changes: the nodes `was` has that `to` has not,
        each with what it is to the project (works on it, or hosts its
        containers) and the repository's dev instances running there, and the
        accounts that reach the repository through `was` alone. A session
        running on either, which refuses the move, is said too."""
        src, dst = prefs.get(name), prefs.get(to)
        have = {dst.get("node") or ""} | set(dst.get("nodes") or []) | set(dst.get("hosts") or [])
        runs = devapp.instance_nodes(name)
        out = []
        # Every node the project it leaves has, dev and hosting:
        # the ones `to` has already said so, the rest offered.
        for nid, kind in ([(src.get("node") or "", "nodes")] + [(n, "nodes") for n in src.get("nodes") or []]
                          + [(n, "hosts") for n in src.get("hosts") or []]):
            if nid and nid not in {x["id"] for x in out}:
                n = nodes.node(nid) or {}
                out.append({"id": nid, "name": n.get("name") or nid, "as": kind, "have": nid in have,
                            "instances": sorted(i for i, at in runs.items() if at == nid)})
        lose = []
        if was:
            for uname, rec in (users.load().get("users") or {}).items():
                u = {**rec, "name": uname}
                if not users.is_admin(u) and users.may_work(u, was) and not users.may_work(u, to):
                    lose.append(uname)
        busy = self._running_on([k for k in (was, to) if k])
        return {"name": name, "label": registry.label(name), "from": registry.label(was) if was else "",
                "to": registry.label(to), "nodes": out, "lose": sorted(x for x in lose if x),
                "things": self._move_things(name, was, have),
                "busy": busy, "node_why": next((w for n in out if not n["have"]
                                                if (w := users.may_node(me, "node", n["id"]))), "")}

    @staticmethod
    def _move_things(name, was, have):
        """The containers and VMs moving `name` out of `was` touches.
        A container is the repository's unless it was given
        to a project: the repository's go with it, and stay with `was` only
        when asked; `was`'s own stay, and go to the project it moves to only
        when asked. A VM is its repository's and always goes with it. Each
        with its node and whether the project it goes to has that node."""
        out = []
        for p, insts in (devapp._load() or {}).items():
            for inst, rec in (insts or {}).items():
                own = devapp.owner_of(p, inst, rec)
                if not own or own not in (name, was):
                    continue
                nid = str((rec or {}).get("node") or "")
                out.append({"kind": "container", "key": f"{p}|{inst}", "name": devapp._pname(p, inst),
                            "node": nid, "node_name": (nodes.node(nid) or {}).get("name") or nid,
                            "reach": nid in have, "goes": own == name})
        for v in vms.view([name]):
            nid = str(v.get("node") or "")
            out.append({"kind": "vm", "key": v.get("key") or "", "name": v.get("name") or "",
                        "node": nid, "node_name": v.get("node_name") or nid, "reach": nid in have, "goes": True})
        return out

    def _archive(self, req):
        """Archive or unarchive a space for the account asking: folded away
        under Archived on their own Spaces page and nothing else, as their
        favorites are theirs; anybody signed in, never a session."""
        name, on = req.get("name", ""), bool(req.get("archived"))
        if self._not_card(name):
            return None
        me = self._who()
        uid = "" if (me or {}).get("session") else users.uid_of(me)
        if not uid:
            return self._json({"error": "an archive is a person's own: a session keeps none"}, 403)
        return self._json(*projects.archive_verb(uid, name, on))

    def _trash(self, req):
        """Move a project out of the workspace: projects.trash, once
        project_busy says nothing holds it (the same guards as renaming)."""
        name = req.get("name", "")
        if self._refused("trash", name):
            return
        if (busy := project_busy(name, "trash")):
            return self._json({"error": busy}, 409)
        body, code = projects.trash(req)
        # Out of its project, which its record keeps: the trash says
        # where it was, and a restore puts it back there.
        if code == 200 and not body.get("error"):
            # Its containers keep running, given to no project until it is
            # put back.
            body = dict(body, project=registry.label(repos.detach(name)), unassigned=devapp.unassign(name))
        return self._json(body, code)

    def _trash_list(self):
        got = projects.trash_list()
        got["items"] = [x for x in got.get("items") or [] if not self._trash_why(x["name"])]
        return self._json(got)

    def _trash_refused(self, name):
        """True, with the 403 already written, when this account may not act
        on the bin, or on this repository in it (_trash_why): restore and
        purge ask the one question."""
        if self._refused("trash"):
            return True
        if why := self._trash_why(name):
            self._json({"error": why}, 403)
            return True
        return False

    def _trash_restore(self, req):
        """A repository out of the bin, back into the project it was in, or
        into the one named (`project`) where that one is gone or another is
        wanted; one from before projects into a project of its own.
        It is never put back into none."""
        if self._trash_refused(field(req, "name")):
            return None
        into = field(req, "project")
        if into and self._not_space(into):
            return None
        if into and self._refused("trash", into):
            return
        was = registry.last_project(projects.restore_dir(field(req, "name")))
        into = into or (was if registry.is_repos(was) else "")
        # Its project deleted since: which one is asked. One deleted before
        # projects came first was in none, and comes back in a project of
        # its own as every repository did then (_place, migration 0010).
        if not into and was:
            return self._json({"error": f"it was in {registry.label(was)}, which is deleted: pick the space "
                                        "to put it back into", "pick": True}, 409)
        body, code = projects.trash_restore(req)
        if code == 200 and not body.get("error"):
            if into:
                repos.add(into, body["name"])
                prefs.regrant(into, [body["name"]])
            else:
                _place({body["name"]})
                into = repos.project_of(body["name"])
            body = dict(body, project=registry.label(into) if into else "", reassigned=devapp.reassign(body["name"]))
        return self._json(body, code)

    def _trash_purge(self, req):
        """Delete a trashed project for good. The guards are in projects.py
        (the path is resolved against the bin and the name has to be typed
        back), and this is only the route to them; asked of the space the
        repository was in (_trash_why)."""
        if self._trash_refused(field(req, "name")):
            return None
        return self._json(*projects.trash_purge(req))

    def _rename(self, req):
        """Rename a project: projects.rename. Only the registry's name
        changes, so nothing running holds it back."""
        name = field(req, "name")
        # Whether it is a project first, then whether this account may: a
        # name that is nothing answered "not taken on" to the owner once
        # their list was explicit, where it is simply not a project.
        if self._not_project(name):
            return
        # A person's own token, given, replaced or taken back, is theirs on
        # any space they may hold git credentials on (git-auth): renaming
        # is Space settings' (everybody pushes with
        # their own token, which a read-only Settings view had refused).
        shown = registry.clean_name(field(req, "to"))
        if shown and shown != registry.label(name):
            if self._refused("rename", name):
                return
        elif self._refused("git-auth", name):
            return
        # The remote's address, its authentication and a token kept as the
        # space's own are its owner's; a person's own token is theirs.
        if (field(req, "address") or field(req, "auth") or req.get("clear_token")) and self._not_link_owner(name):
            return
        # Nothing on disk moves: the name shown is the registry's, so
        # a session, a terminal or a container holding the project is not
        # in the way of it. The account a link names is the asker.
        return self._json(*projects.rename({**req, "_uid": users.uid_of(self._who())}))

    def _not_link_owner(self, name):
        """Where a repository's remote is, how it pushes, its deploy key and
        whether it is linked at all are its owner's
        (one git host link, which only the owner changes): the space's owner
        or AerieOS's (membership.may_manage). True, with the refusal sent,
        for anybody else; each person's own token stays theirs to give."""
        if membership.may_manage(self._who(), name):
            return False
        self._json({"error": f"where {name} links and how it pushes are its owner's to change: "
                             f"ask {membership.owner_name(name) or 'its owner'}"}, 403)
        return True

    def _project_auth(self, req):
        """What credential this project's remote uses, and what else it
        could: projects.auth_answer."""
        name = field(req, "name")
        # The Repository section's question, about a project this account
        # sees: it says how the project's remote authenticates, to
        # anybody who may hold git credentials there, since each gives their
        # own token; its owner's controls are gated where they write.
        if self._not_project(name) or self._refused("git-auth", name):
            return None
        # Test: a read and a dry-run push with what it
        # authenticates with, or with a token typed and not saved yet.
        if req.get("action") == "test":
            # ...and the stored token measured on the host again.
            if not req.get("token"):
                forgeaccess.token_changed(name)
            return self._json(*projects.auth_test(name, str(req.get("token") or ""), uid=users.uid_of(self._who())))
        # Its own deploy key, made or pasted beside the token:
        # the private half goes to the root-only helper and no
        # further.
        if str(req.get("action") or "").startswith("key-"):
            if self._not_link_owner(name):
                return None
            return self._json(*projects.deploy_key(name, str(req["action"]), str(req.get("key") or "")))
        body, code = projects.auth_answer(name)
        if code == 200:
            # What the asker's own key store keeps, to link the project to,
            # and whose account the project is linked to now.
            body["store"] = accountkeys.forges_of(users.uid_of(self._who()))
            # Who has given the project a token, by name, and
            # whether each is signed in now; what the asker's own press
            # would run with.
            body["givers"] = _givers_said(name, users.uid_of(self._who()))
            # Whether the asker may change the link, and whose it is:
            # the page draws the owner's controls dead
            # for anybody else, under one line naming them.
            body["owner"] = {"me": membership.may_manage(self._who(), name), "name": membership.owner_name(name)}
            body["runs_as"] = _token_said(name, users.uid_of(self._who()))
            lk = body.get("linked") or {}
            if lk.get("uid"):
                # `host` holds the entry's id since entries have ids: its host said.
                fg = accountkeys.forge_of(lk["uid"], lk.get("host")) or {}
                lk["id"], lk["host"] = lk.get("host"), fg.get("host") or lk.get("host")
                acct = next((u for u in users.all_users() if u.get("uid") == lk["uid"]), {})
                lk["name"] = acct.get("name") or "an account that is gone"
                lk["mine"] = lk["uid"] == users.uid_of(self._who())
        return self._json(body, code)

    def _project_ftp(self, req):
        """A project's file access over FTP (ftp.py): what it is, for
        whoever sees the project, and a change, for an account with File
        access Write on it (users.may's ftp)."""
        if not (name := self._project_asked(req, files=True)):
            return None
        me = self._who() or {}
        may_set = not users.may(me, "ftp", name)
        if req.get("action") == "set":
            if self._refused("ftp", name):
                return None
            return self._json(*ftp.save(name, req, me.get("name") or "?"))
        # Who has access, and the port, are the setter's to know: anybody
        # else learns only whether it is on.
        v = ftp.view(name, may_set, users.uid_of(me) if me else "")
        if not may_set:
            v = {"on": v["on"], "may_set": False, "status": v["status"], "node": v["node"], "port": v["port"],
                 "two_factor": v["two_factor"]}
        return self._json(v)

    def _project_pin(self, req):
        """A space made one of this account's favorites or not, kept as its
        pin: whether Home shows it and the Spaces page's Favorites chip finds
        it (projects.pin). No session is touched and nothing is blocked: this
        is the one control of the three that is purely about the view."""
        # A person's own set: any signed-in account
        # may pin for itself.
        me = self._who() or {}
        return self._json(*projects.pin(users.uid_of(me), req.get("name", ""), bool(req.get("pinned"))))

    def _project_group(self, req):
        """Put a project in one of this account's groups, take it out, or
        rename a group (projects.set_group, rename_group), or delete one
        (delete_group): a label for the Projects page, nothing more."""
        me = self._who() or {}
        if "rename" in req:
            return self._json(*projects.rename_group(users.uid_of(me), field(req, "rename"), field(req, "to")))
        if "delete" in req:
            return self._json(*projects.delete_group(users.uid_of(me), field(req, "delete")))
        name = field(req, "name")
        if self._not_card(name):
            return None
        return self._json(*projects.set_group(users.uid_of(me), name, field(req, "group")))

    def _project_color(self, req):
        """Give a project one of the colors for this account alone, or none
        (projects.set_mark): worn by its card, its tabs and its bar."""
        me = self._who() or {}
        name, color = field(req, "name"), field(req, "color")
        if self._not_card(name):
            return None
        if color and color not in prefs.COLORS:
            return self._json({"error": f"color is one of {', '.join(prefs.COLORS)}, or none: not {color}"}, 400)
        return self._json(*projects.set_mark("color", users.uid_of(me), name, color))

    def _session(self, req):
        """Kill a session, or say whether one asked to end has. Closing a tab
        that owns a Claude conversation should end it, or detached sessions
        accumulate invisibly behind a tidy UI."""
        session = req.get("session", "")
        # Whether a session asked to end on a node has ended yet (a Restart
        # going on waiting, nodes.session_kill_wait): by the node's own name
        # for it, which says whose it is.
        if req.get("action") == "gone":
            name = str(req.get("name") or "")[:120]
            if self._not_theirs(name):
                return None
            return self._json({"gone": nodes.session_gone(str(req.get("node") or ""), name)})
        if req.get("action") != "kill":
            return self._json({"error": "unknown action"}, 400)
        if self._not_theirs(session):
            return None
        # Wherever it runs, with already gone as ended (end_session). A name
        # that is not a live session never becomes a `-t` argument: nothing
        # runs for it. By node id when the row said which, and by name alone
        # for a caller that only knows the name (a tab closing).
        return self._result(end_session(session, str(req.get("node") or ""), wait=req.get("wait") is True))

    def _get_move(self):
        """GET /api/move: a move armed here (and, asked with
        ?pieces=1, what a bundle may carry with each piece's size), or this
        controller moved, or this state arrived by a move with the nodes
        not yet here; an administrator's. An armed move asks the new
        address whether it landed on the way, once a minute at most."""
        me = self._who() or {}
        q = self._q()
        with contextlib.suppress(Exception):                     # noqa: BLE001 (the ask never holds the read)
            move.ask_new()
        out = {**move.status(), "arrived": move.restored(), "here": _page_url(), "not_here": move.not_yet_here()}
        # An armed move to an address some node cannot reach, said while it stands.
        if out.get("prepared") and not out.get("moved"):
            far = move.far_nodes(out.get("to", ""), [(n.get("name"), (n.get("agent") or {}).get("addr"), nodes.tunnel_host(n)) for n in nodes.node_list()
                                                     if n.get("kind") == "agent" and n.get("state") != "retired"])
            out["far"] = move.far_said(far, out.get("to", "")) if far else ""
        # Whether a move may land here (_move_land): a fresh controller's,
        # and on a stick only once the projects have a place on the disks.
        # A move lands only while this controller is first set up
        # (never a merge into one in use).
        # A landing cut midway is finished by landing again, whatever it
        # carried in before it stopped (its accounts, its nodes, its record).
        cut = bool(move.cut_landing())
        fresh = cut or (users.accounts_in_use() <= 1 and nodes.only_this_machine() and not settings.get("setup_done") and not setup_finished())
        # ...and whether this account may land it (_move_land's own test):
        # the page's poll carries the name alone, never the role.
        owner = users.is_owner(me)
        out["land"] = {"fresh": fresh, "cut": cut, "owner": owner, "stick": nodes.on_stick(), "held": nodes.workspace_held() if fresh else "",
                       # The token given on the first page: the landing asks for the bundle alone.
                       "token_kept": bool(fresh and owner and move.setup_token())}
        if q.get("pieces", [""])[0] == "1":
            out["pieces"] = move.pieces()
        return self._json(out)

    def _move(self, req):
        """POST /api/move: prepare (the move armed, the token
        answered once, a bundle packed), forget (withdrawn), moved (this
        controller marked moved to the new one, read-only from here on),
        ask (the new address asked now whether the bundle landed).
        The owner's."""
        act = field(req, "action")
        if act == "prepare":
            stores = req.get("stores")
            r = move.prepare(self._principal(), field(req, "to"), repos=req.get("repos") is True, carry_key=req.get("carry_key") is True,
                             stores=[str(k) for k in stores if isinstance(k, str)] if isinstance(stores, list) else None)
            if r.get("ok"):
                db.audit(self._principal(), "move-prepare", "", {"to": r.get("to", ""), "repos": req.get("repos") is True})
                far = move.far_nodes(r.get("to", ""), [(n.get("name"), (n.get("agent") or {}).get("addr"), nodes.tunnel_host(n)) for n in nodes.node_list()
                                                       if n.get("kind") == "agent" and n.get("state") != "retired"])
                if far:
                    r["said"] = [move.far_said(far, r["to"])]
            return self._result(r)
        if act == "backup":
            # A copy to keep under a token of its own, no move armed;
            # the token is answered once, as a move's is.
            stores = req.get("stores")
            r = move.backup_bundle(self._principal(), repos=req.get("repos") is True, carry_key=req.get("carry_key") is True,
                                   stores=[str(k) for k in stores if isinstance(k, str)] if isinstance(stores, list) else None)
            if r.get("ok"):
                db.audit(self._principal(), "move-backup", "", {"repos": req.get("repos") is True, "size": r.get("size", 0)})
            return self._result(r)
        if act == "pack":
            # The bundle packed now, the page waiting on it with its button
            # saying so (a download link said nothing
            # for as long as the packing took); then fetched by name.
            r = move.pack_bundle()
            return self._result(r)
        if act == "forget":
            r = move.forget(self._principal())
            if r.get("ok"):
                db.audit(self._principal(), "move-forget", "", {})
            return self._result(r)
        if act == "moved":
            r = move.mark_moved(field(req, "to") or move.status().get("to", ""))
            db.audit(self._principal(), "moved", "", {"to": r.get("to", "")})
            return self._json(r)
        if act == "ask":
            learned = move.ask_new(force=True)
            return self._json({"ok": True, "moved": learned, **move.status()})
        return self._json({"error": "action is prepare, pack, backup, forget, moved or ask"}, 400)

    def _move_peer(self):
        """/api/v1/move/*: what the two controllers say to each
        other, each a proof under the move key. GET landed: the old
        controller asking the new whether its bundle landed. POST landed:
        the new controller telling the old it did. GET bundle: the new
        install pulling the bundle, packed fresh. No credential of either
        side travels, and nothing here opens the bundle."""
        path = self.path.split("?")[0]
        q = {k: v[0] for k, v in self._q().items()}
        if path == "/api/v1/move/landed" and self.command == "GET":
            return self._json(*move.answer_asked(q))
        if path == "/api/v1/move/landed" and self.command == "POST":
            req = self._read_json()
            if req is None:
                return None
            return self._json(*move.take_landing(req))
        if path == "/api/v1/move/bundle" and self.command == "GET":
            p, why, st = move.serve_fetch(q)
            if why:
                return self._json({"error": why}, st)
            return self._send_bundle(Path(p), move.pulled_headers(q))
        return self._json({"error": "no such verb"}, 404)

    def _send_bundle(self, p, also=None):
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", f'attachment; filename="{p.name}"')
        self.send_header("Content-Length", str(p.stat().st_size))
        for k, v in (also or {}).items():
            self.send_header(k, v)
        self.end_headers()
        with open(p, "rb") as f:
            shutil.copyfileobj(f, self.wfile)

    def _get_move_bundle(self):
        """GET /api/move-bundle[?name=]: the bundle as a download, packed
        fresh under the armed move's key at this moment, or the
        one just packed by name; the owner's."""
        # ?name= is the bundle the page just packed (action pack), served as
        # it is; with no name, packed fresh here as before.
        q = self._q()
        name = q.get("name", [""])[0]
        if not name:
            r = move.pack_bundle()
            if r.get("error"):
                return self._json({"error": r["error"]}, 404)
        p = move.bundle_path()
        if p and name and p.name != name:
            return self._json({"error": "that bundle has been packed again since: press Download the bundle again"}, 404)
        if not p:
            return self._json({"error": "no move is prepared"}, 404)
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", f'attachment; filename="{p.name}"')
        self.send_header("Content-Length", str(p.stat().st_size))
        self.end_headers()
        with open(p, "rb") as f:
            shutil.copyfileobj(f, self.wfile)

    def _get_move_backup(self):
        """GET /api/move-backup?name=: the controller's backup packed under a
        token of its own, as a download; the owner's."""
        q = self._q()
        p = move.backup_path(q.get("name", [""])[0])
        if not p:
            return self._json({"error": "no such backup here: make one with Download a backup"}, 404)
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", f'attachment; filename="{p.name}"')
        self.send_header("Content-Length", str(p.stat().st_size))
        self.end_headers()
        with open(p, "rb") as f:
            shutil.copyfileobj(f, self.wfile)

    def _get_backup(self):
        """GET /api/backup: the password set or not, the last
        copy, where the copies go and the copies found; an administrator's."""
        me = self._who() or {}
        # ...with whether this account is the owner, whose Back up now and
        # Download are (_backup's own test): the poll carries the name alone.
        # ...and the disks and shares a copy may also go to, off the machine.
        also = set(str(settings.get("backup_also") or "").split())
        other = [{"id": r.get("id"), "name": r.get("name"), "kind": r.get("kind"), "ro": bool(r.get("ro")), "on": r.get("id") in also}
                 for r in extmounts.rows() if r.get("id") and r.get("name")]
        return self._json(backup.status() | {"owner": users.is_owner(me), "other": other})

    def _backup(self, req):
        """POST /api/backup {action: now}: a copy written now, the owner's."""
        if field(req, "action") != "now":
            return self._json({"error": "action is now"}, 400)
        r = backup.make(self._principal(), "asked")
        if r.get("ok"):
            db.audit(self._principal(), "backup", "", {"name": r.get("name", ""), "where": r.get("where", [])})
        return self._result(r)

    def _get_backup_file(self):
        """GET /api/backup-file?name=NAME: a copy under the state as a
        download, the owner's; sealed, so a download is only ever a sealed
        file."""
        name = (self._q().get("name") or [""])[0]
        if not backup.name_ok(name):
            return self._json({"error": "which copy?"}, 400)
        p = Path(STATE) / "backup" / name
        if not p.is_file():
            return self._json({"error": "no such copy under the state"}, 404)
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.send_header("Content-Length", str(p.stat().st_size))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with open(p, "rb") as f:
            shutil.copyfileobj(f, self.wfile)

    def _restore_page(self, error=""):
        """GET /login/restore: the first run's third way in, a
        saved configuration found on this machine's disks or uploaded, and
        its backup password."""
        found = backup.found(_own_pool_mounts())
        rows = "".join(f'<label class="pick"><input type="radio" name="found" value="{html_escape(c["path"])}"{" checked" if i == 0 else ""}> '
                       f'{html_escape(c["name"])} · {html_escape(c["host"] or "this machine")} · {time.strftime("%d %b %Y %H:%M", time.gmtime(c["made_at"]))}'
                       f'{"" if c.get("carries_key") else " · without the install key: its sign-ins and tokens stay locked until the key is given under Controller, Keys"}</label>'
                       for i, c in enumerate(found))
        # This machine's own pools from before: a stick that died
        # left them never exported, under another host id, so a new stick
        # imports them only when asked; the copies they hold are listed then.
        nid = _own_node_id()
        back = [p for p in ((nodes.node(nid) or {}).get("reported") or {}).get("pools_importable") or [] if p.get("elsewhere")] if nid else []
        pools = ("".join(f'<label class="pick"><input type="radio" name="pool" value="{html_escape(p["name"])}"{" checked" if i == 0 else ""}> '
                         f'{html_escape(p["name"])} · {html_escape(p.get("state") or "")}</label>' for i, p in enumerate(back))
                 + '<label for="pc">The pool\'s name, typed again</label><input id="pc" name="pool_confirm" autocomplete="off">'
                   '<button type="submit" formaction="/setup/restore-pool" formnovalidate>Bring the pool back</button>') if back else ""
        fields = RESTORE_FIELDS.replace("<!--FOUND-->", (f'<p class="note">Found on this machine\'s disks, newest first:</p>{rows}' if rows
                                                         else '<p class="note">No copy found on this machine\'s disks yet; upload one below'
                                                              + (', or bring back a pool it used before, where copies are kept.' if back else '.') + '</p>'))
        fields = fields.replace("<!--POOLS-->", (f'<p class="note">On this machine\'s disks, pools last used by its system before (a stick that died leaves them so): '
                                                 f'bringing one back as it was finds the copies it holds. Never one whose disks another running machine uses.</p>{pools}') if pools else "")
        body = (LOGIN_HTML
                .replace("<!--TITLE-->", "restore a saved configuration")
                .replace("<!--SAID-->", "Restoring a saved configuration?")
                .replace("<!--ACTION-->", "/setup/restore")
                .replace("<!--FIELDS-->", fields)
                .replace("<!--ERR-->", f'<p class="err">{html_escape(error)}</p>' if error else "")
                .replace("<!--NAME-->", "").replace("<!--NEXT-->", "/")
                .replace("<form ", '<form enctype="multipart/form-data" ', 1)
                .replace("<!--BANNER-->", featuresoff.banner_html())).encode()
        self._card_page(body)

    def _setup_restore_pool(self):
        """POST /setup/restore-pool: one of this machine's own pools from
        before brought back, before an owner exists, so the copies it holds
        are found; its name typed again, as Storage's Import anyway."""
        if users.unreadable():
            return self._login_page(ACCOUNTS_UNREADABLE)
        if users.all_users():
            return self._login_page("This controller already has an account: its pools are imported on the Storage page.")
        if (why := self._setup_shut()):
            return self._login_page(why, setup=True)
        n = self._content_length()
        if not 0 < n <= 1 << 20:
            return self._restore_page("pick a pool and type its name; a copy to upload goes with Restore it")
        form = self._read_body(n)
        if form is None:
            return None
        spool = Path(STATE) / f".move-restore-pool-{os.getpid()}-{threading.get_ident()}"
        try:
            with open(spool, "wb") as f:
                f.write(form)
            fields, _f = move.split_form(spool, self.headers.get("Content-Type", ""), "bundle", spool.with_name(spool.name + ".file"))
        except (OSError, ValueError) as e:
            return self._restore_page(f"the form could not be read: {e}")
        finally:
            for p in (spool, spool.with_name(spool.name + ".file")):
                with contextlib.suppress(OSError):
                    p.unlink()
        name, typed = fields.get("pool", ""), fields.get("pool_confirm", "").strip()
        nid = _own_node_id()
        if not nid:
            return self._restore_page("this machine's node has not reported yet: wait a minute and open this page again")
        r = nodes.node_storage_pool("setup:restore", nid, {"pool": "import", "name": name, "force": True, "confirm": typed})
        if r.get("error"):
            return self._restore_page(r["error"])
        return self._restore_page(f"bringing {name} back: open this page again in a minute, and the copies it holds are listed")

    def _setup_restore_post(self):
        """POST /setup/restore: a found copy or an uploaded one with the
        backup password, before an owner exists, held to the version gate,
        restored, and the dashboard re-executed on the restored state."""
        if users.unreadable():
            return self._login_page(ACCOUNTS_UNREADABLE)
        if users.all_users():
            return self._login_page("This controller already has an account; a saved configuration lands only on a fresh install.")
        if (why := self._setup_shut()):
            return self._login_page(why, setup=True)
        n = self._content_length()
        if not 0 < n <= 16 << 30:
            return self._restore_page("the upload is empty or past 16 GB")
        # Room for it said before a byte is taken, as a landing's is.
        no_room = move.room_for(n, Path(STATE))
        if no_room:
            return self._restore_page(no_room)
        # ...and one at a time, as a landing is: they share the spool's name.
        if not _landing_lock.acquire(blocking=False):
            return self._restore_page("a restore or a move is landing here already: wait for it to end")
        self._landed = False
        try:
            return self._setup_restore_held(n)
        finally:
            if not self._landed:
                _landing_lock.release()

    def _setup_restore_held(self, n):
        """_setup_restore_post's own work, under the landing lock, which is
        let go unless it ends in the restart."""
        spool = Path(STATE) / f".move-restore-upload-{os.getpid()}"
        file_part = spool.with_name(spool.name + ".file")
        try:
            with open(spool, "wb") as f:
                left = n
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            # The form read a megabyte at a time, its file part to a file of
            # its own (never whole in memory).
            fields, uploaded = move.split_form(spool, self.headers.get("Content-Type", ""), "bundle", file_part)
            password, found = fields.get("password", ""), fields.get("found", "")
            if not password:
                return self._restore_page("the backup password is needed")
            if uploaded:
                src = str(file_part)
            else:
                known = {c["path"] for c in backup.found(_own_pool_mounts())}
                if found not in known:
                    return self._restore_page("pick a copy found on this machine, or upload one")
                src = found
            r = backup.restore(src, password)
        except (OSError, ValueError) as e:
            return self._restore_page(f"the restore did not land: {e}")
        finally:
            with contextlib.suppress(OSError):
                file_part.unlink()
            with contextlib.suppress(OSError):
                spool.unlink()
        if r.get("error"):
            return self._restore_page(r["error"])
        # The restart set off before the answer is written, as a landing's
        # is: the state is swapped by now and nothing here writes again
        # until it starts on it, so a browser gone during a long restore
        # must not be what the restart waited for.
        self._landed = True
        threading.Timer(1.5, lambda: os.execv(sys.executable, sys.orig_argv)).start()
        print(f"dashboard: a saved configuration restored here: {r.get('counts')}; restarting on its state", flush=True)
        body = (LOGIN_HTML
                .replace("<!--TITLE-->", "restored")
                .replace("<!--SAID-->", "Restored: the dashboard is starting on the saved configuration. Sign in as you did there in a moment.")
                .replace("<!--ACTION-->", "/login").replace("<!--FIELDS-->", "").replace("<!--ERR-->", "")
                .replace("<!--NAME-->", "").replace("<!--NEXT-->", "/").replace("<!--BANNER-->", "")).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Refresh", "8; url=/")
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()

    def _move_page(self, error=""):
        """GET /login/move: the first run's other way in: a
        controller's bundle and its token, before anybody owns this one."""
        # On a stick the form is not offered: the disks come first, under a
        # setup account (STICK_MOVE_FIRST).
        fields = (f'  <p class="note">{html_escape(STICK_MOVE_FIRST)}</p>\n  <p class="note"><a href="/">Back to the first page</a>.</p>'
                  if nodes.on_stick() else MOVE_FIELDS)
        body = (LOGIN_HTML
                .replace("<!--TITLE-->", "move a controller here")
                .replace("<!--SAID-->", "Moving a controller here?")
                .replace("<!--ACTION-->", "/setup/move")
                .replace("<!--FIELDS-->", fields)
                .replace("<!--ERR-->", f'<p class="err">{html_escape(error)}</p>' if error else "")
                .replace("<!--NAME-->", "").replace("<!--NEXT-->", "/")
                .replace("<form ", '<form enctype="multipart/form-data" ', 1)
                .replace("<!--BANNER-->", featuresoff.banner_html())).encode()
        self._card_page(body)

    def _setup_move_post(self):
        """POST /setup/move: the bundle and the token, taken before an owner
        exists (closed the moment there is one), held to the version gate,
        restored, and the dashboard re-executed on the restored state. Not on
        a stick: there the machine's disks are set up
        first, under an account, and the move lands from Controller settings."""
        if users.unreadable():
            return self._login_page(ACCOUNTS_UNREADABLE)
        if users.all_users():
            return self._login_page("This controller already has an account; a move lands only on a fresh install.")
        if (why := self._setup_shut()):
            return self._login_page(why, setup=True)
        if nodes.on_stick():
            return self._move_page(STICK_MOVE_FIRST)
        r, why = self._receive_move(Path(STATE))
        if why:
            return self._move_page(why)
        # The restart set off before the answer is written, as _move_land's
        # is: a browser gone meanwhile does not leave the dashboard serving
        # the state it swapped, with nothing able to write.
        threading.Timer(1.5, lambda: os.execv(sys.executable, sys.orig_argv)).start()
        move.drop_setup_token()
        print(f"dashboard: a controller moved here from {r.get('from') or 'another home'}: {r.get('counts')}; restarting on its state", flush=True)
        body = (LOGIN_HTML
                .replace("<!--TITLE-->", "moved")
                .replace("<!--SAID-->", "The controller is here now")
                .replace("<!--ACTION-->", "/login")
                .replace("<!--FIELDS-->", '<p class="note">Its state landed and the dashboard is restarting on it. Sign in with an account it had; '
                                          f'{len(r.get("nodes") or [])} node(s) will check back in as each knocks on this address. '
                                          'This page reloads in a moment.</p><meta http-equiv="refresh" content="6; url=/">')
                .replace("<!--ERR-->", "").replace("<!--NAME-->", "").replace("<!--NEXT-->", "/")
                .replace("<!--BANNER-->", featuresoff.banner_html())).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _move_land(self):
        """POST /api/move-land: a move landed while the controller is first
        set up (before Finish), by the owner of a fresh controller, the form as the first run's (the token
        with the bundle file or the old controller's address). Its state
        replaces this one's, the setup account's with it, which is set aside
        as a reset's is. On a stick only once the
        projects have a place on the machine's disks, and spooled and
        unpacked there, never on the stick."""
        me = self._who() or {}
        if not users.is_owner(me) or me.get("session"):
            return self._json({"error": "moving a controller here is its owner's"}, 403)
        cut = bool(move.cut_landing())
        if (settings.get("setup_done") or setup_finished()) and not cut:
            return self._json({"error": "a move lands only while a controller is first being set up: this one has finished its setup, and a move is never merged into a controller in use"}, 409)
        # A landing cut midway left the bundle's accounts and nodes here:
        # landing it again is what finishes it, so they do not refuse it.
        if not cut and (users.accounts_in_use() > 1 or not nodes.only_this_machine()):
            return self._json({"error": "a move lands only on a fresh controller: this one has other accounts or nodes, which it would replace"}, 409)
        where = Path(STATE)
        if nodes.on_stick():
            held = nodes.workspace_held()
            if held:
                return self._json({"error": held}, 409)
            where = Path(WORKSPACE)
        r, why = self._receive_move(where, work_root=where if where != Path(STATE) else None)
        if why:
            return self._json({"error": why}, 400)
        move.drop_setup_token()
        print(f"dashboard: a controller moved here from {r.get('from') or 'another home'}: {r.get('counts')}; restarting on its state", flush=True)
        # The restart set off before the answer is written, so a browser gone
        # meanwhile does not leave the dashboard serving the state it swapped.
        threading.Timer(1.5, lambda: os.execv(sys.executable, sys.orig_argv)).start()
        self._json({"ok": True, "nodes": len(r.get("nodes") or []), "from": r.get("from") or ""})
        return None

    def _receive_move(self, where, work_root=None):
        """The move's form taken into a spool under `where` a megabyte at a
        time, the bundle from it or pulled from the old controller, and
        restored: (result, "") or (None, why)."""
        n = self._content_length()
        if not 0 < n <= 16 << 30:
            return None, "the upload is empty or past 16 GB"
        # One landing at a time: two at once shared a spool, one's
        # sweep deleted the other's, and the first one's restart came in the
        # middle of the second's swap. Held through the restart a landing
        # ends in; let go when it fails.
        if not _landing_lock.acquire(blocking=False):
            return None, "a move is landing here already: wait for it to end"
        try:
            r, why = self._receive_move_held(where, n, work_root)
        except BaseException:
            _landing_lock.release()
            raise
        if why:
            _landing_lock.release()
        return r, why

    def _receive_move_held(self, where, n, work_root):
        # What a power loss left of a landing before this one: its
        # spool and working folders, never the mark of a landing cut midway
        # nor the backup a landing keeps, which say what is where.
        for old in Path(where).glob(".move-*"):
            if old.name in (move.LANDING_MARK, move.BACKUP_DIR):
                continue
            shutil.rmtree(old, ignore_errors=True) if old.is_dir() else old.unlink(missing_ok=True)
        spool = Path(where) / f".move-upload-{os.getpid()}"
        # Room for it and what it unpacks to, said before a byte is taken.
        no_room = move.room_for(n, spool.parent)
        if no_room:
            return None, no_room
        file_part = spool.with_name(spool.name + ".file")
        try:
            with open(spool, "wb") as f:
                left = n
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            # The form read a megabyte at a time, its file part to a file of
            # its own (never whole in memory).
            fields, bundle = move.split_form(spool, self.headers.get("Content-Type", ""), "bundle", file_part)
            token, frm = fields.get("token", "") or move.setup_token(), fields.get("from", "")
            if not token or not (bundle or frm):
                return None, "the move token is needed, with the bundle file or the old controller's address"
            if bundle:
                os.replace(file_part, spool)
            else:
                # The pull: the bundle fetched from the old
                # controller under a proof the token derives.
                why = move.fetch_bundle(frm, token, str(spool))
                if why:
                    return None, why
            r = move.restore(str(spool), token, work_root=work_root, pulled_from="" if bundle else frm)
        except (OSError, ValueError) as e:
            return None, f"the move did not land: {e}"
        finally:
            with contextlib.suppress(OSError):
                file_part.unlink()
            with contextlib.suppress(OSError):
                spool.unlink()
        if r.get("error"):
            return None, r["error"]
        return r, ""

    def _get_reset(self):
        """GET /api/reset: how a Reset that un-enrolls its nodes first is
        getting on: each node, done or why not, and the error that stopped
        it. An administrator's."""
        if self._refused("controller-read"):
            return None
        return self._json({k: v for k, v in _reset_job.items() if k != "started"})

    def _get_project_sessions(self):
        """GET /api/project-sessions?project=NAME: every account's sessions on
        the project, for its settings dialog. An administrator's."""
        q = self._q()
        name = q.get("project", [""])[0]
        if self._refused("settings", name) or self._not_project(name):
            return None
        return self._json({"sessions": projsessions.of(name)})

    def _project_sessions(self, req):
        """POST /api/project-sessions {project, action: "end", session, node}:
        an administrator ending one of them (projsessions.py)."""
        name = field(req, "project")
        if self._refused("settings", name) or self._not_project(name):
            return None
        if field(req, "action") != "end":
            return self._json({"error": "unknown action"}, 400)
        return self._result(projsessions.end(name, field(req, "session"), field(req, "node")))

    def _not_theirs(self, session):
        """True, with the 403 written, when this account may not act on that
        session: end it or type a macro into it.

        A session is its owner's. Its name says whose (u_<uid>~...), and the
        owner's own on this container keep bare names, so a bare name is the
        owner's. Nobody acts on anybody else's, administrators included: a
        key in another person's Claude session is an answer to a question
        it asked them. A session's token is held to its own project as well,
        the way everything else it does is. The one exception is ending one,
        an administrator's, from a project's settings (projsessions.py);
        keys and typing stay the account's.
        """
        who = self._who() or {}
        mine = users.uid_of(who)
        owner = tmux_owner(session) or users.uid_of(users.get(users.owner_name() or ""))
        ok = bool(mine) and owner == mine
        if ok and who.get("session"):
            base = tmux_base(session)
            stem = agents._SLOT.sub("", base.split("-", 1)[1] if "-" in base else "")
            proj = tmux_name(who["session"])
            ok = stem == proj or stem.startswith(proj + "-")
        if not ok:
            self._json({"error": "that session is not yours"}, 403)
        return not ok

    def _session_on_node(self, session, node=""):
        """The node session row this page-name means, or None. For the
        three key paths, which type into a node's session through its
        agent exactly as they type into this container's tmux."""
        if session in {s["name"] for s in tmux_sessions()} and not node:
            return None
        return next((s for s in node_tmux_sessions() if s["name"] == session
                     and (not node or s["node_id"] == node)), None)

    def _chat(self, req):
        """Read a conversation, send into one, or mark one seen: chat.converse.

        Who may read what is decided HERE and not in chat.py: a direct
        conversation is its two ends' and a project feed is whoever may see
        the project. The store holds lines; the door decides.
        """
        me, uid = self._account()
        if not me:
            return None
        act = field(req, "action") or "read"
        store = users.load()["users"]
        by_name = {n: u.get("uid") for n, u in store.items() if u.get("uid")}
        who, proj = field(req, "who"), field(req, "project")
        if proj:
            # may_see, not may_work: a project's channel is the group chat for
            # everybody on it, and saying something in one is not a change to
            # the project. So an administrator, who is shown every project,
            # can read and answer every channel, which is what makes it
            # useful to them, while a user has the channels they were given
            # and no others. The list marks which are actually theirs.
            if not users.may_see(me, proj):
                return self._json({"error": refusals.NO_SPACE}, 403)
            key, box = f"p:{proj}", ("project", proj)
        elif who:
            other = by_name.get(who)
            if not other or other == uid:
                return self._json({"error": refusals.NO_ACCOUNT}, 403)
            key, box = f"dm:{other}", ("dm", other)
        else:
            return self._json({"error": "name a person or a space"}, 400)

        return self._json(*chat.converse(act, me, uid, box, key, req.get("text", ""),
                                         {u: n for n, u in by_name.items()}))

    def _say(self, req):
        """Type a message into a CLAUDE session and press Enter.

        The one place this server types free text into a pane, and every
        restriction on it is load-bearing. /api/send deliberately takes a
        macro name and never a command string, because a pane is usually a
        shell and free text there is arbitrary execution. This is the
        exception an account with no shell needs: its Claude session is a
        read-only terminal, so the only way to say anything is through here,
        and it is narrowed until the exception cannot become the rule:

          * the session has to be a `claude-…` one, matched against a project
            this account can actually see. Not a name from the request: a
            shell session named through here would be exactly the hole;
          * it has to be this account's conversation, by the same holder
            record the proxy checks;
          * control characters are stripped (macros.say), so a message
            cannot move the cursor, clear the screen, or carry an escape
            sequence.

        What is left is text into Claude's own input box, which is what the
        person would have typed if they had a terminal.
        """
        me = self._who()
        want = str(req.get("session", ""))
        # THEIR OWN session on a project they can work on. The name carries the
        # account (roadmap #24), so this is one comparison rather than a
        # lookup: a name that is not the one this account's session would have
        # is somebody else's conversation, and typing into it is the thing a
        # read-only console must not become.
        project = next((name for name in project_names(me)
                        if want in [users.tmux_prefix(me) + n for n in agent_sessions(name)]), "")
        if not project or users.may(me, "claude", project):
            return self._json({"error": "not a session of yours"}, 403)
        on_node = self._session_on_node(want, str(req.get("node") or ""))
        if want not in {x["name"] for x in tmux_sessions()} and not on_node:
            return self._json({"error": "that conversation is not running"}, 409)
        return self._json(*macros.say(want, req.get("text", ""), on_node))

    def _send(self, req):
        """Type a macro's command lines into a shell session of the caller's
        and press Enter: macros.send. Neither kind is a command string from
        the request: a name from the fixed tables, or the id of a list the
        controller has stored."""
        session, name, cid = (req.get("session", ""), req.get("macro", ""),
                              req.get("custom", ""))
        if self._not_theirs(session):
            return None
        # A shell the page has just opened comes up as its tab connects, and
        # on a node is known here only from the node's next heartbeat: with
        # `wait` (seconds, at most a minute) this waits for it rather than
        # the page sending again and again.
        try:
            wait = max(0.0, min(60.0, float(req.get("wait") or 0)))
        except (TypeError, ValueError):
            wait = 0.0
        deadline = time.time() + wait
        while True:
            body, code = macros.send(session, name, cid,
                                     self._session_on_node(session, str(req.get("node") or "")))
            if code != 400 or not str(body.get("error") or "").startswith("no such session") or time.time() >= deadline:
                return self._json(body, code)
            time.sleep(1)


def _quiet_post(path, req):
    """Whether this POST is one QUIET_POSTS leaves out of the audit."""
    if path not in QUIET_POSTS:
        return False
    if QUIET_POSTS[path] is None:
        return True
    word, left_out = QUIET_POSTS[path]
    return isinstance(req, dict) and isinstance(req.get(word), str) and req[word] in left_out


class Server(tls.WrapOnItsThread, ThreadingHTTPServer):
    """The listen queue a room of people and sessions needs. socketserver's
    default is 5 connections waiting to be accepted: at 129 arriving together
    the kernel reset the rest, and the ones it kept retried on a backoff that
    turned seconds into a minute. Threads are daemons so a stop is not held
    up by a request still being answered. One port, both ways
    (tls.py): a connection that opens a TLS handshake is wrapped in the
    certificate loaded, the rest served as plain http, so whoever speaks
    http is answered as before while a node's pinned channel and a browser
    at https are answered over TLS; the look is on the request's own thread
    (tls.WrapOnItsThread)."""
    request_queue_size = 128
    daemon_threads = True


# ---- function coverage ----------------------------------------
# Under `aerie tests coverage` the harness names a file, and every function of
# this dashboard's own python that any thread enters is counted and written
# there, every few seconds and on the way out. A profile hook, not a trace
# hook: call and return events only, which is what function coverage needs
# and a tenth of the cost of line events. Nothing here runs otherwise.
_COV_OUT = os.environ.get("AERIE_COVERAGE_OUT", "")
_cov_counts = {}
_cov_lock = threading.Lock()
_COV_HERE = str(HERE)


def _cov_profile(frame, event, arg):
    if event != "call":
        return
    co = frame.f_code
    if not co.co_filename.startswith(_COV_HERE):
        return
    key = f"{co.co_filename}:{co.co_firstlineno}:{co.co_name}"
    with _cov_lock:
        _cov_counts[key] = _cov_counts.get(key, 0) + 1


def _cov_write():
    with _cov_lock:
        body = json.dumps({"suite": os.environ.get("AERIE_COVERAGE_SUITE") or "server",
                           "counts": dict(_cov_counts)})
    tmp = _COV_OUT + ".tmp"
    with contextlib.suppress(OSError):
        Path(tmp).write_text(body)
        os.replace(tmp, _COV_OUT)


def _cov_start():
    sys.setprofile(_cov_profile)
    threading.setprofile(_cov_profile)

    def loop():
        while True:
            time.sleep(3)
            _cov_write()
    threading.Thread(target=loop, daemon=True, name="coverage").start()
    atexit.register(_cov_write)


def give(module, **parts):
    """Hand `module` what it reads from the rest of the program, by name.
    Each name is one the module already holds a place for, so a misspelt
    one stops the start here and never becomes a global nobody reads."""
    unknown = sorted(k for k in parts if not hasattr(module, k))
    if unknown:
        raise TypeError(f"{module.__name__} takes nothing called {', '.join(unknown)}")
    for name, value in parts.items():
        setattr(module, name, value)


# What wire() sets and the handlers read; nothing reads one before main()
# has called wire().
_SERVER_LOCK = None     # the open file whose lock makes this the one server on its state
SECRET = b""            # the key the session cookie is signed with
NODES_DOWN = ""         # why the node store did not open; empty when it did


def wire():
    """Everything this program does to become a running controller, in
    the order it has to happen: the one-server lock, the state gate and
    its migrations, each module handed what it needs, the stores opened
    and the leftovers of the last run cleared. main() calls it first;
    importing this file runs none of it."""
    global _SERVER_LOCK, SECRET, NODES_DOWN
    # The one server on this state, held for the process's life.
    _SERVER_LOCK = _one_server(STATE)
    # ...and says who it is, beside the lock: the supervisor asks whether the
    # dashboard runs and which process to stop by this pid (scripts/lib/
    # supervise.sh), where it looked for this file's name on any command line.
    with contextlib.suppress(OSError):
        (STATE / ".server.pid.new").write_text(f"{os.getpid()}\n")
        os.replace(STATE / ".server.pid.new", STATE / ".server.pid")
    # Before anything below writes to it: a /config newer than this build, or
    # older than it migrates from, is refused here in one sentence, a fresh one
    # is stamped, and one about to migrate is copied first (stateversion.py).
    stateversion.gate(STATE)
    SECRET = _session_secret()
    layout.configure(state=STATE, write_json=write_json, lock=_state_lock)
    agent_conv_load()
    bellseen.configure(state=STATE, write_json=write_json)
    notices.configure(state=STATE, write_json=write_json)
    troubles.configure(state=STATE, write_json=write_json)
    schedules.configure(state=STATE, write_json=write_json)
    # What an Update is, for the one dialog every Update press opens: the
    # signed index's entry at the pin this build takes, an entry's history
    # and a pack at a pin, the pack kept here, where a row's maker says
    # what changed, and an agent's sessions running on a node.
    updates.configure(
        history_at=toolpacks.history_at,
        entry_of=lambda name, official: (catalogindex.official if official else catalogindex.named)(
            catalogindex.index(settings.get("catalog_url") or None).get("index"), name),
        look=lambda url, commit, sha256, path: toolpacks.fetch(url, commit, shipped={r["name"] for r in toolchains.load_toolchains()},
                                                               sha256=sha256, path=path),
        kept=lambda name: (toolpacks.packs().get(name) or {}).get("manifest"),
        notes_of=lambda row: next((p.get("notes") for p in toolchains.TOOLCHAINS if p["name"] == row["name"]), None),
        running=lambda nid, agent: toolchains.agent_running(nid, {p: (pr.get("node") or "") for p, pr in prefs.all_projects().items()}, agent))
    spaceschedules.configure(prefs_get=prefs.get, devapp=devapp, devactions=devactions, kube=kube, key_of=repos.key_of,
                             label=registry.label, is_project=registry.is_project, deploy=_schedule_deploy,
                             ask=phone.ask_schedule, audit=db.audit,
                             owner=lambda project: (membership.owner_of(repos.key_of(project)),
                                                    membership.owner_name(repos.key_of(project)) or "the space's owner"))
    # `aerie toolchains install|update|remove` refuses when CLAUDECODE is set, and the
    # message it prints tells the session to ask the operator to use this page.
    # So this page must never carry that variable, and it can: `aerie dashboard dev`
    # is normally run *by* a session, and the server it starts inherits whatever
    # that session had. One line here, rather than trusting every launcher to
    # remember, because the failure looks like the dashboard refusing to obey the
    # operator and quoting its own name as the workaround.
    os.environ.pop("CLAUDECODE", None)
    product.unset(os.environ, "AGENT")      # ...and any coding agent's mark, under every name it has had
    toolchains.configure(run=run, write_json=write_json, state=STATE,
                         project_nodes=lambda: {p: (pr.get("node") or "") for p, pr in prefs.all_projects().items()},
                         workspace=WORKSPACE)
    catalogindex.configure(state=STATE, write_json=write_json)
    catalogrows.configure(state=STATE, write_json=write_json, audit=lambda *a: db.audit(*a))   # db is imported below
    toolpacks.configure(state=STATE, write_json=write_json,
                        unpack=lambda aid, dest: projects.unpack_archive(aid, dest))
    # The catalog's mirror: its index when the catalog does not
    # answer, and its bundles for the fetches of what it pins.
    catalogmirror.configure(state=STATE, unpack=lambda aid, dest: projects.unpack_archive(aid, dest))
    give(catalogindex, mirror_index=catalogmirror.index)
    give(toolpacks,
         mirror_bundle=catalogmirror.bundle,
         # This build's version, for a pack's works_with.
         running_version=lambda: image_stamp().get("version") or "")
    # ...and for a catalog entry that says the lines it works with: one for
    # another line is not listed.
    give(library, fits=toolpacks.fits)
    # A sideloaded pack's coding agent is offered where this install says so.
    # (Asked for the first time before the settings are loaded, further down.)
    give(toolpacks, sideload_agents=lambda: bool("settings" in globals() and settings.get("sideload_agents")))
    give(toolchains, packs_rows=toolpacks.recipes, packs_changed=prefs.retable)
    toolchains.refresh_packs()
    # ...and what the last check found is read against the catalog with
    # those rows in it, which is the catalog it answered.
    toolchains.reload_versions()
    notify.configure(run=run,
                     # A session on a node: found by the name the page uses,
                     # told through its agent (roadmap #24). Resolved at call
                     # time: the nodes module is imported further down.
                     on_node=lambda s: next((x for x in node_tmux_sessions() if x["name"] == s), None),
                     node_tell=lambda *a, **k: nodes.tell_wait(*a, **k),
                     # How the session's agent folds a long line typed into
                     # its box, as its row says (agent.pasted).
                     folded=session_folded)
    users.configure(state=STATE, write_json=write_json)
    chat.configure(state=STATE, write_json=write_json)
    # Notes of the moment, written on every edit a session makes: not waited
    # onto the disk (statefile.write_json's sync).
    overlap.configure(state=STATE, workspace=WORKSPACE, write_json=lambda p, d: write_json(p, d, sync=False))
    plugins.configure(state=STATE, write_json=write_json)
    testreg.configure(write_json=write_json, state=STATE)
    forges.configure(run=run, state=STATE, write_json=write_json)
    rules.configure(write_json=write_json, state=STATE, actor=writer_name)
    codebase.configure(workspace=WORKSPACE)
    # The three stores above configure this one too; done here as well so the
    # endpoint works even if none of them has been touched yet this process.
    pending.configure(write_json=write_json, state=STATE)
    # The Settings tab's own store: the knobs the operator sets from
    # the page rather than the environment. The builder home is where the commit
    # identity lands.
    settings.configure(write_json=write_json, state=STATE)
    give(settings, forget_runners=lambda: runners.reset())
    # A catalog entry with no proof is not listed here (packformat.taken):
    # a tool reads a whole index, a controller lists what is proven.
    give(packformat, unproven_ok=lambda: False)
    bugs.configure(write_json=write_json, state=STATE, tell=notify.tell,
                   tmux_name=tmux_name, workspace=WORKSPACE, actor=writer_name,
                   releases=lambda p: roadmap.releases(p),
                   changelog_refs=lambda p, k, linked=None, commits=None: roadmap.changelog_refs(p, k, linked, commits),
                   changelog_lines=lambda p: roadmap.unreleased_lines(p))
    findings.configure(write_json=write_json, state=STATE, workspace=WORKSPACE)
    phone.configure(write_json=write_json, state=STATE, workspace=WORKSPACE)
    artifacts.configure(workspace=WORKSPACE, worktrees=WORKTREES, state=STATE, write_json=write_json)
    # This process is hardened before any key is loaded: no core dump, not
    # dumpable, its memory kept from swap where the limit lets it.
    hardening.apply()
    signing.configure(state=STATE, project_name=PROJECT_NAME)
    # Keys kept open before the install had an install key, sealed now that it
    # has one; a key that cannot be opened is left as it is and
    # said on its project's Signing view.
    try:
        if (_sealed := signing.seal_all()):
            print(f"dashboard: sealed {_sealed} signing key(s) under the install's key", flush=True)
    except OSError as e:
        print(f"dashboard: signing keys left as they were, not sealed: {e}", flush=True)
    gitcreds.configure(state=STATE, seal_fn=signing.seal, unseal_fn=signing.unseal,
                       sealing_fn=lambda: signing.MASTER is not None)
    tls.configure(state=STATE, seal_fn=signing.seal, unseal_fn=signing.unseal,
                  sealing_fn=lambda: signing.MASTER is not None)
    csp.configure(state=STATE)
    sessionsasked.configure(state=STATE, write_json_fn=write_json)
    try:
        if (_sealed := gitcreds.seal_all()):
            print(f"dashboard: sealed {_sealed} git token(s) under the install's key", flush=True)
    except OSError as e:
        print(f"dashboard: git tokens left as they were, not sealed: {e}", flush=True)
    # ...and the settings' secrets, the tunnel's and Cloudflare's tokens.
    give(settings, seal=signing.seal, unseal=signing.unseal, sealing=lambda: signing.MASTER is not None)
    try:
        if (_sealed := settings.seal_all()):
            print(f"dashboard: sealed {_sealed} setting(s) under the install's key", flush=True)
    except OSError as e:
        print(f"dashboard: settings' secrets left as they were, not sealed: {e}", flush=True)
    membership.configure(state=STATE, write_json=write_json)
    roles.configure(state=STATE, write_json=write_json)
    registry.configure(state=STATE, workspace=WORKSPACE, write_json=write_json)
    repos.configure(state=STATE, write_json=write_json, registry=registry, workspace=WORKSPACE)
    gitview.configure(workspace=WORKSPACE,
                      worktrees=WORKTREES,
                      tell=notify.tell, tmux_name=tmux_name, state=STATE,
                      accounts=account_names,
                      owner_uid=lambda: users.uid_of(users.get(users.owner_name() or "")),
                      working=claude_working, owner_name=users.owner_name,
                      session_open=owner_session_open, sessions=sessions_anywhere,
                      git_env=lambda me, name: {k: v for k, v in {**projects._git_env(),
                                                                  **users.git_env(me, name)}.items()
                                                if k != "DASHBOARD_AUTH"},
                      may_push=projects.may_push, exclude=mapping.exclude,
                      audit=lambda *row: None if NODES_DOWN else db.audit(*row),
                      host_of=forges.host_label, ci_of=lambda n: ciwatch.read(n),
                      ci_fix=lambda n, where: ciwatch.fix(n, where))
    paths.configure(state=STATE, workspace=WORKSPACE)
    workspace.configure(workspace=WORKSPACE, state=STATE)
    give(workspace,
         packs_json=toolpacks.catalog_json,
         toolchains_json=catalogrows.text,
         agents_json=agents.rows_json)
    # The coding agents installed packs bring, beside the table's.
    give(agents, pack_source=toolpacks.offered_agents)
    # The lists read off the agents' rows (the models and efforts a person
    # may keep) were built above, before the kept packs could be read: read
    # again now that they can. Built empty, every kept pick read as unset,
    # and the next save of that person's settings wrote it back without them.
    prefs.retable()
    give(workspace, packs_files=toolpacks.hosted_files)
    memory.configure(run=run, workspace=WORKSPACE,
                     claude_projects=CLAUDE_PROJECTS, tmux_name=tmux_name,
                     write_json=write_json, state=STATE)
    memory.configure_log(write_json=write_json, state=STATE, actor=writer_name)
    roadmap.configure(write_json=write_json, state=STATE, tell=notify.tell,
                   tmux_name=tmux_name, settle=notify.settle, actor=writer_name)
    roadmap.configure_verbs(bugs_mod=bugs)
    # A memory edit marks the list's unsaved flag, and presence names the others
    # and says when a session last read the list; both are the roadmap's.
    give(memory, mark_unsaved=roadmap.mark_unsaved)
    give(chat, users=users)
    give(presence,
         account_names=lambda: {u.get("uid"): n for n, u in users.load()["users"].items()
                                if u.get("uid")},
         readers=roadmap.readers)
    preamble.configure(rules_mod=rules, roadmap_mod=roadmap, bugs_mod=bugs, live=live_block)
    # ...and a project of several repositories': its name, id and
    # repositories, for the part that briefs a session on all of them.
    # Only one of several: every repository is in a project, and one
    # alone was told it was "a project of 1 repositories".
    give(preamble,
         repos_fn=lambda p: ((registry.label(k), registry.pid(k), [(m, registry.label(m)) for m in repos.members(k)])
                             if (k := repos.project_of(p)) and len(repos.members(k)) > 1 else None),
         project_fn=lambda p: (registry.label(k), registry.pid(k)) if (k := repos.project_of(p)) else None)
    brief.configure(workspace=WORKSPACE, state=STATE, write_json=write_json)
    design.configure(workspace=WORKSPACE, state=STATE, write_json=write_json)
    wiki.configure(state=STATE, workspace=WORKSPACE, write_json=write_json,
                   push_record_fn=lambda p: projects.load_push().get(p),
                   token_helper_fn=projects.token_helper, parse_fn=forges.parse,
                   config_fn=lambda d: gitrelay.config(d), env_fn=projects._git_env)
    undo.configure(roadmap=roadmap, bugs=bugs, rules=rules, design=design, memory=memory, wiki=wiki,
                   pending_mod=pending)
    cilogs.configure(state=STATE, workspace=WORKSPACE, push_record_fn=lambda p: projects.load_push().get(p),
                     config_fn=lambda d: gitrelay.config(d), parse_fn=forges.parse)
    ciwatch.configure(state=STATE, workspace=WORKSPACE, write_json_fn=write_json,
                      projects=lambda: sorted(d.name for d in WORKSPACE.iterdir()
                                              if d.is_dir() and not d.name.startswith(".")))
    logs.configure(state=STATE, write_json=write_json)
    give(logs,
         diag_report=lambda: diag.report(),
         diag_log=lambda **kw: diag.log(**kw),
         audit=lambda *row: db.audit(*row),
         conversation_text=lambda rid: reports.conversation(rid))
    idle.configure(state=STATE, write_json=write_json,
                   # A changed rule reaches every node on its next poll rather
                   # than its next ten-minute hello.
                   changed=lambda: [nodes.ask_hello(n["id"]) for n in nodes.node_list()
                                    if n.get("kind") == "agent"])
    # On boot, because that is when a generation was just rotated in and the oldest
    # one fell off the end of the policy; then every hour (log_sweep_loop below).
    logs.prune()
    try:
        if settings.boot_channel():
            print("dashboard: the boot asked for the dev channel: updates follow the pre-releases", flush=True)
    except Exception as e:                                # noqa: BLE001 (a start must not fail on this)
        print(f"dashboard: the boot's channel not taken: {e}", flush=True)
    # The briefing reads a project's own settings for its "While tests run"
    # section (what a change asked for during a run does); prefs is imported
    # after preamble is configured, so it is handed over here.
    give(preamble,
         prefs_mod=prefs,
         # A project with no repository: its briefing says so, its parts
         # that need a notebook are left out, and its guard refuses git.
         work_of=repos.is_work)
    give(rules, work_of=repos.is_work)
    give(preamble,
         label_of=registry.label,
         id_of=registry.pid,
         # The tool packs alone: a coding agent's pack is its agent, said
         # with the agents and never as a tool a session calls.
         # ...and only the ones a session is in fact given: one removed, or
         # one that does not fit this release, is in no session's view.
         packs_of=lambda: {n: preamble.pack_said(n, r) for n, r in toolpacks.packs().items()
                           if not (r.get("manifest") or {}).get("pack_agent") and not r.get("removed")
                           and toolpacks.fits(r.get("manifest"))},
         node_gpu=_project_node_gpu)
    prefs.configure(write_json=write_json, state=STATE)
    prefs.configure_repos(project_of=repos.project_of, members=repos.members, is_repos=registry.is_repos, keys=registry.repos_keys)
    give(users, home_of=repos.key_of)
    give(roles, label_of=registry.label)
    give(projects, key_of=repos.key_of)
    give(roles, home_of=repos.key_of)
    # Said again, now that prefs exists: users.git_identity resolves a per-project
    # override of the commit author, and that override lives in prefs, which is
    # configured after users because the login path must not depend on it.
    users.configure(state=STATE, write_json=write_json, project_prefs=prefs.for_user,
                    # The nodes of an account's projects: what a node grant's
                    # scope "mine" means.
                    # Its list names projects: each read through its
                    # repositories, whose settings carry the project's node.
                    nodes_of=lambda u: {n for p in (u.get("projects") or []) for r in (repos.members(p) or [p])
                                        for n in prefs._nodes_of(prefs.get(r) or {})})
    give(devapp, label_of=registry.label)
    # ...and whether a port an app would publish answers on its node already,
    # asked from here as the node's address.
    nasapps.configure(state=STATE, write_json=write_json, answers=lambda nid, port: _port_answers(nid, port))
    termws.configure(agent_dir=nodes.AGENT_DIR)
    tokenkeys.configure(agent_dir=nodes.AGENT_DIR)
    # Each account's public key on a node, to seal its sign-ins with.
    give(nodes,
         token_pubs=lambda nid: tokenkeys.pubs(nid, [u["uid"] for u in users.all_users() if u.get("uid")]),
         token_stale=tokenkeys.under_previous,
         can_seal=lambda: signing.MASTER is not None)
    # The node data plane first, because devapp's job claim asks it which node
    # work belongs to. Guarded: a database that will not open (a corrupt file, a
    # full disk) must degrade to the dashboard this always was, not take down the
    # page that is the operator's way to see what is wrong; nodes.py's readers
    # and audit already no-op when it never came up.
    try:
        nodes.configure(state=STATE)
        NODES_DOWN = ""
    except Exception as e:                                    # noqa: BLE001
        NODES_DOWN = str(e)
        print(f"[dashboard] node store unavailable: {e}", flush=True)
    # The registry answers hello; the catalog is toolchains.py's. Joined here
    # rather than by one importing the other, which is the same seam every
    # other module pair uses.
    give(nodes,
         layout_of=toolchains.layout_for_node,
         # ...and the pin of this controller's own TLS key, which a hello names
         # and an enrollment carries.
         tls_pin=tls.key_pin,
         tls_reach=tls.node_reach,
         # ...and a toolchain or image job pressed while another writes the
         # store waits behind it rather than being refused.
         store_gate=toolchains.store_gate,
         # The accounts' SMB passwords and a share's names.
         smb_users=users.smb_users,
         smb_resolve=users.smb_resolve)
    # ...and a node's relay opened and hung up, as a terminal opens it.
    give(nodes, relay_open=lambda host, port, pin: termws.relaytls().connect(host, port, pin, timeout=5).close())
    # ...and who a share names, which is whose share password is kept.
    give(users, share_named=nodes.smb_named)
    # ...and a share password made, changed or taken away reaches the
    # machine serving the shares on its next poll, not its ten-minute hello.
    give(users, smb_moved=lambda: [nodes.ask_hello(n["id"]) for n in nodes.node_list() if nodes.own_machine(n)])
    # ...and whether setup has ended, which closes a screen's open login.
    # A landing cut midway is not an end: its setting came with the
    # bundle, and the way in is wanted most then.
    give(nodes, setup_over=lambda: bool(users.owner_name() and settings.get("setup_done") and not move.cut_landing()))
    # ...and the weeks-long record of the own machine's samples.
    history.configure(state=STATE)
    give(nodes, history_add=history.add)
    # ...and the other disks and shares it mounts.
    extmounts.configure(state=STATE, write_json=write_json, seal=signing.seal, unseal=signing.unseal,
                        sealing=lambda: signing.MASTER is not None)
    give(nodes, ext_mounts=extmounts.wanted)
    # ...and the backups it copies, the bell and Home reading their last runs.
    storebackups.configure(state=STATE, write_json=write_json)
    roothooks.configure(state=STATE)
    give(nodes,
         store_backups=storebackups.wanted,
         backup_summary=lambda rows: storebackups.summary(rows, schedules.scheduled_backups(_own_node_id() or "")))
    # ...and its encrypted pools' passphrases, none in Safe mode.
    poolkeys.configure(state=STATE, write_json=write_json, seal=signing.seal, unseal=signing.unseal,
                       sealing=lambda: signing.MASTER is not None)
    give(nodes,
         pool_keys=lambda unlocked: poolkeys.wanted(unlocked, safe_mode=held.safe_mode()),
         pool_keys_set=poolkeys.set_key,
         pool_keys_offer=poolkeys.offer,
         pool_keys_forget=poolkeys.forget)
    if (_sealed := poolkeys.seal_all()):
        print(f"dashboard: sealed {_sealed} pool passphrase(s) under the install's key", flush=True)
    # What each added pack is configured with per node: kept sealed,
    # handed in the hello with the node's store root.
    packconfig.configure(state=STATE, write_json=write_json, seal=signing.seal, unseal=signing.unseal,
                         sealing=lambda: signing.MASTER is not None,
                         # A person's own answers, under their own key.
                         account_key=lambda uid: accountkeys.key_of(uid), open_with=signing.open_with,
                         store_root=lambda nid: (lambda st: (st.get("path") or "") + ("/" + st["scope"] if st.get("scope") else ""))(
                             (((nodes.node(nid) or {}).get("reported") or {}).get("stores") or {}).get("toolchains") or {}))
    give(nodes,
         pack_config=lambda nid: packconfig.for_node(nid, toolpacks.configs()),
         pack_people=lambda nid: packconfig.for_people(nid, toolpacks.configs()))
    if (_sealed := extmounts.seal_all()):
        print(f"dashboard: sealed {_sealed} share password(s) under the install's key", flush=True)
    # ...and the digest of the bb bundle, so a node can tell from hello alone
    # whether the bb its sessions run is the one this controller ships.
    give(nodes,
         bundle_digest=lambda: workspace.bundle()["digest"],
         # ...and the list of the files a release ships in it, for the Nodes
         # page's status: what this install holds, and whether its build signed it.
         bundle_files=lambda: (lambda b: (b["files"], b["files_signed"]))(workspace.bundle()),
         idle_minutes=idle.minutes,
         session_tokens_for=session_tokens_for)
    # A project born with a starting version commits it the way the
    # Artifacts tab gives a first version (projects._init).
    give(projects, first_version=lambda name, value, env: version.init(name, value, by="operator", env=env))
    # Each session kept to its own project's network: the setting is
    # the node's, what each project owns there is devapp's.
    # ...and the containers': whether each project's are kept apart
    # here, and what each compose project may reach, whatever the sessions'
    # switch says.
    give(nodes,
         session_net_for=lambda nid: (({"on": True, "own": router.with_peers(_with_vmnets(nid, devapp.session_net_own(nid)))}
                                       if nodes.session_net_on(nid) else {"on": False, "own": {}})
                                      # Containers kept apart on every node; the agents
                                      # read ctr_on, so it is still said.
                                      | {"ctr_on": True, "ctr": devapp.container_net_own(nid),
                                         # Whether this node's VMs may reach its LAN.
                                         "vm_lan": bool(((nodes.node(nid) or {}).get("config") or {}).get("vm_lan"))}),
         # The job logs are the only copy of what a node's job wrote, and are kept
         # no longer than the log policy says. Swept once here for whatever ended
         # while this controller was down; a running one sweeps a project as its
         # own jobs end, which is when it gains a log.
         # The one log policy (the Logs section's days) reaches the job logs,
         # and Clear reaches them too.
         log_days=logs.days)
    give(logs, clear_job_logs=nodes.clear_job_logs, node_logs=nodes.logs_for_download, redact=diag.redact)
    try:
        _gone = nodes.prune_job_logs()
        if _gone:
            print(f"[dashboard] job logs: dropped {_gone} past the policy", flush=True)
    except Exception as e:                                # noqa: BLE001
        print(f"[dashboard] job log sweep skipped: {e}", flush=True)
    runners.configure(run=run, nodes=None if NODES_DOWN else nodes)
    if not NODES_DOWN:
        jobs.configure(nodes_module=nodes)
        give(toolchains, nodes=nodes, end_agent_sessions=nodeagents.end_sessions)
        give(emulator, nodes=nodes)
        give(phone, nodes=nodes)       # every adb command is a job on a node
        # A compose action the AGENT ran still has records to write here; this is
        # where the module that queued it finishes it (roadmap #18).
        nodes.on_done("compose", devactions.compose_done)
    # What Allow on a rebuild request actually starts (the Docker row's `ask`).
    # Outside the block above: the ask has nothing to do with the node registry,
    # and a controller without one still has projects whose containers run.
    give(phone,
         rebuilder=devactions.rebuild,
         container_maker=containers.create_container,
         container_free=containers.name_free,
         container_builds=containers.build_refusal,
         instance_maker=devactions.make_instance)
    # What a renamed project is called now, for the name Send offers.
    give(devapp, label_of=registry.label)
    give(phone,
         env_writer=lambda project, text, instance: devapp.write_env(project, text, instance or devapp.MAIN),
         ctl_runner=containers.ctl_on)
    macros.configure(state=STATE, write_json=write_json, lock=_state_lock, run=run,
                     tmux_sessions=tmux_sessions, tmux_base=tmux_base,
                     session_tmux=lambda nid, ops: nodes.session_tmux(nid, ops))
    give(phone,
         remover=devactions.remove_instance,
         # ...and what the tab's verbs and the asking need about who is asking
         # (phone.verb): the projects an account sees, a project's node and its Run
         # its container dial, a container held to its project's node.
         users=users,
         project_names=lambda who: set(project_names(who)),
         project_node=lambda p: prefs.get(p)["node"],
         project_hosts=lambda p: prefs.get(p).get("hosts") or [],
         dial=lambda p: prefs.get(p)["devbuild"],
         on_project_node=devapp.on_project_node)
    give(phone,
         run_denied=devapp.RUN_DENIED,
         net_nudge=net_nudge,
         resolve_artifact=artifacts.resolve,
         artifact_list=artifacts_of)
    # ...and what the Artifacts tab's read composes (artifacts.tab_view).
    give(artifacts,
         listing_of=artifacts_of,
         account_names=account_names,
         build_state=build_state,
         instance_states=devactions.row_states,
         capture_days=lambda name: prefs.get(name)["capture_days"],
         dev_keep=lambda name: prefs.get(name)["dev_keep"],
         phone_summary=lambda name, uid: phone.summary(
             prefs.get(name)["node"], uid,
             nodes.node(prefs.get(name)["node"]) if prefs.get(name)["node"] and not NODES_DOWN else None))
    # The settings dialog's save (prefs.dialog_save).
    prefs.configure_dialog(WORKSPACE=WORKSPACE, pin_instances=devapp.pin_to_current_node,
                           end_agents=end_agents, net_nudge=net_nudge,
                           node_of=nodes.node, host_only=nodes.host_only, nodes_up=lambda: not NODES_DOWN,
                           held_changed=wssync.held_changed)
    mfa.configure(STATE=STATE, seal=signing.seal, unseal=signing.unseal,
                  sealing=lambda: signing.MASTER is not None)
    try:
        if (_sealed := mfa.seal_all()):
            print(f"dashboard: sealed {_sealed} authenticator secret(s) under the install's key", flush=True)
    except OSError as e:
        print(f"dashboard: authenticator secrets left as they were, not sealed: {e}", flush=True)
    accountkeys.configure(state=STATE, nodes_under=lambda uid, k: tokenkeys.sealed_under(_node_seals(), k, uid))
    # An unlock that gives up less: a person's tokens opened per
    # use for the window they pick, each use logged for them, and a store under
    # a key of their own opened only while they have unlocked it.
    unlocks.configure(state=STATE, key_under_install=accountkeys.key_under_install, open_entry=accountkeys.open_entry_with,
                      entry_of=accountkeys._entry, own_of=accountkeys.own_of, set_for=accountkeys.set_unlock_for,
                      live=logins.live, stamp_of=users.stamp_of, ts=tokenkeys.ts, wipe=hardening.wipe,
                      run_dir=os.environ.get("AERIE_HANDOUT_DIR") or "")
    unlocks.clear_all_handouts()
    # Who is signed in now: the rows the cookies name, and a device
    # signed in as the account counts the same way.
    logins.configure(state=STATE, days=SESSION_DAYS,
                     devices_of=lambda uid: devices.listed({"uid": uid}))
    reach.configure(state=STATE, write_json=write_json, seal=signing.seal, unseal=signing.unseal,
                    sealing=lambda: signing.MASTER is not None)
    router.configure(state=STATE, write_json=write_json, seal=signing.seal, unseal=signing.unseal,
                     sealing=lambda: signing.MASTER is not None, node_list=nodes.node_list,
                     node_name=lambda nid: (nodes.node(nid) or {}).get("name") or nid,
                     node_addr=lambda nid: str((nodes.node(nid) or {}).get("addr") or ((nodes.node(nid) or {}).get("agent") or {}).get("addr") or ""),
                     project_names=lambda: list(prefs.all_projects(WORKSPACE)), job_add=nodes.job_add,
                     job_get=lambda jid: nodes.job(jid, with_log=True),
                     node_gpu=lambda nid: bool(((nodes.node(nid) or {}).get("reported") or {}).get("gpu_card")),
                     container_gone=lambda name: not devapp.is_file_source(name))
    connections.configure(state=STATE, write_json_fn=write_json, audit_fn=lambda by, verb, target, detail: db.audit(by, verb, target, detail))
    connections.kind("setting", "Controller setting", "install", _conn_settings, _conn_setting_forget)
    connections.kind("git", "Space's git token", "space", _conn_git, _conn_git_forget)
    connections.kind("router", "Model router key", "shared", _conn_router, _conn_router_forget)
    clusters.configure(state=STATE, write_json=write_json, seal=signing.seal, unseal=signing.unseal,
                       sealing=lambda: signing.MASTER is not None, used=lambda cid: connections.used("cluster", cid),
                       owner_of=kube.owner_of)
    k3s.configure(state=STATE, write_json=write_json, seal=signing.seal, unseal=signing.unseal,
                  sealing=lambda: signing.MASTER is not None, node_list=nodes.node_list,
                  node_name=lambda nid: (nodes.node(nid) or {}).get("name") or nid,
                  node_addr=lambda nid: str((nodes.node(nid) or {}).get("addr") or ((nodes.node(nid) or {}).get("agent") or {}).get("addr") or ""),
                  nginx_on=lambda nid: bool(nginxproxy.deployed(devapp, nid)), run_wait=nodes.run_wait, clusters=clusters)
    kube.configure(state=STATE, write_json=write_json, clusters=clusters, space_id=registry.pid,
                   space_of_id=lambda sid: registry.resolve(sid) if re.fullmatch(r"P\d+", str(sid or "")) else "")
    deploys.configure(remote_url=lambda repo: gitview.remote_url(WORKSPACE / repo), key_of=repos.key_of,
                      nodes_of=devapp.nodes_of, node=nodes.node, host_only=nodes.host_only, own_machine=nodes.own_machine,
                      k3s_node_of=k3s.node_of_cluster, k3s_container=k3s.container_name, access=clusters.access,
                      snapshot_at=workspace.snapshot_at, snapshot_path=workspace.path_for,
                      token_line=lambda repo, uid: gitcreds.read_line(repo, uid, why="deploy") or "",
                      job_add=nodes.job_add, job=nodes.job, tree=lambda repo: WORKSPACE / repo,
                      compose_of=lambda repo: devapp.compose_file(repo), tools_of=toolchains.node_has)
    give(workspace, own_git=gitview.own_dir)
    nodes.on_done("exec:deploy", deploys.done)
    nodes.on_done(agents.LOGIN_JOB, _signin_done)
    give(phone, deployer=_session_deploy)
    kubeview.configure(clusters=clusters)
    connections.kind("cluster", "Kubernetes cluster", "shared",
                     lambda: [{"ref": c["id"], "name": c["name"], "uses": f"deploys to {c['server']}", "sealed": True,
                               "go": ["clusters", c["id"]]} for c in clusters.listing()["clusters"]],
                     lambda ref, by: clusters.forget(ref))
    give(gitcreds,
         on_added=lambda p: connections.added("git", p, by=_acting_name()),
         on_gone=lambda p: connections.gone("git", p),
         on_used=lambda p: connections.used("git", p))
    # Every module that seals under the install key: one left out kept its
    # secrets under the key before, and lost them when that went.
    # The name of the key that seals now, which a sealed text carries beside its seal.
    give(sealtext, key_id=lambda: installkey.fingerprint(signing.MASTER).replace(" ", "") if signing.MASTER else "")
    # Ahead of the passes below, which seal what it keeps: its certificates' keys and the ACME account's.
    nginxproxy.configure(state=STATE, write_json=write_json, node_list=nodes.node_list,
                         node_name=lambda nid: (nodes.node(nid) or {}).get("name") or nid,
                         taken_ports=devapp.taken_ports, seal_fn=signing.seal, unseal_fn=signing.unseal,
                         sealing_fn=lambda: signing.MASTER is not None)
    if (_sealed := nginxproxy.seal_all()):
        print(f"dashboard: sealed {_sealed} private key(s) of nginx's certificates under the install key", flush=True)
    # ...and the accounts' share passwords, each an NT hash that stands for its password on every share.
    give(users, seal=signing.seal, unseal=signing.unseal, sealing=lambda: signing.MASTER is not None)
    give(move, open_nt=users.smb_nt_of)
    # ...and what the containers another system ran were set with, their environments among it.
    adoptapps.configure(state=STATE, seal_fn=signing.seal, unseal_fn=signing.unseal, sealing_fn=lambda: signing.MASTER is not None)
    if adoptapps.seal_all():
        print("dashboard: sealed the settings of the containers another system ran under the install key", flush=True)
    if (_sealed := users.smb_seal_all()):
        print(f"dashboard: sealed {_sealed} share password(s) under the install key", flush=True)
    installkey.configure(passes=(signing.seal_all, gitcreds.seal_all, settings.seal_all, mfa.seal_all,
                                 accountkeys.seal_all, reach.seal_all, router.seal_all, extmounts.seal_all,
                                 poolkeys.seal_all, packconfig.seal_all, projects.deploy_keys_seal_all, tls.seal_all,
                                 clusters.seal_all, k3s.seal_all, nginxproxy.seal_all,
                                 users.smb_seal_all, adoptapps.seal_all),
                         nodes_previous=lambda: tokenkeys.sealed_under(_node_seals(), signing.PREVIOUS)
                         if signing.PREVIOUS else 0,
                         again=STATE / "seal-again")
    installkey.note_made()
    installkey.settle()
    # Every account's own key made at the start that can seal it, a fresh
    # install's first and an upgraded one's first alike, rather than when it is
    # first needed; one added later has its own made then.
    for _u in users.all_users():
        if _u.get("uid"):
            accountkeys.key_of(_u["uid"])
    transcripts.configure(workspace=WORKSPACE,
                          root_for=lambda uid: (Path(home_for(uid)) / ".claude" / "projects")
                          if home_for(uid) else CLAUDE_PROJECTS,
                          state=STATE, write_json=write_json)
    profiletab.configure(users=users,
                         claude_email=lambda uid: ", ".join(sorted(
                             {v["email"] for v in claudegrant.nodes_of(home_for(uid)).values()}, key=str.lower)),
                         agent_emails=lambda uid: claudegrant.emails_of(home_for(uid)),
                         plugins_of=plugins.of,
                         node_names=lambda: {n["id"]: n["name"]
                                             for n in ([] if NODES_DOWN else nodes.node_list())},
                         logs_of=lambda me: transcripts.mine(
                             users.uid_of(me), project_names(me)),
                         agent_rows=agents.rows,
                         node_list=lambda: [] if NODES_DOWN else nodes.node_list(),
                         agent_version=lambda n, aid: nodeagents.version(n, aid),
                         signed_on=lambda uid, aid: claudegrant.nodes_of(home_for(uid), aid),
                         signin_cannot=lambda n, aid: signin.cannot(n, aid))
    devapp.configure(workspace=WORKSPACE, state=STATE, write_json=write_json,
                     log_dir=logs.log_dir, field=field,
                     # The repositories of the space a repository is in.
                     siblings=lambda p: repos.members(repos.project_of(p)),
                     node_for=nodes.node_for if not NODES_DOWN else None,
                     # A hosting-only node has no docker address here: the controller
                     # holds no key to a VPS, and every `docker compose config` and
                     # data-directory mkdir addressed at it waited out a 30s ssh
                     # timeout, twice per nginx Save on a hosting node, holding the server
                     # with it. With no address
                     # the config check runs the compose plugin here, which parses
                     # without a daemon, and the directory is the agent's to make.
                     node_addr=(lambda nid: "" if nodes.host_only(nid) else nodes.ssh_addr_of(nid)) if not NODES_DOWN else None,
                     queue=nodes if not NODES_DOWN else None,
                     runner=jobs if not NODES_DOWN else None,
                     project_node=lambda p: prefs.get(p)["node"],
                     project_nodes=lambda p: prefs.get(p)["nodes"],
                     node_paths=nodes.node_paths if not NODES_DOWN else None,
                     node_reported=(lambda nid: (nodes.node(nid) or {}).get("reported") or {}) if not NODES_DOWN else None)
    # The layer on top of it: the compose runner is its, so it is the one that
    # hands jobs.py the function.
    devactions.configure(runner=jobs if not NODES_DOWN else None)
    home.configure(nodes_mod=nodes, devapp_mod=devapp)
    give(home, backups_summary=lambda rows: storebackups.summary(rows, schedules.scheduled_backups(_own_node_id() or "")))
    give(devapp,
         gpu_why=gpu_container_why,
         room_why=lambda nid: nodes.room_short(nid, nodes.room_floor_for(nid)) if nid else "")
    give(nodes, room_floor_gb=room_floor_gb)
    give(nodes, agent_updates=agent_updates, agent_first=agent_first)
    # ...each node's own where its page sets one.
    give(devapp, container_mem_gb=lambda nid="": nodes.room_of(nid, "container_mem_gb", settings.get("container_mem_gb")))
    # ...and what its request() needs about who is asking, and who hears.
    give(devactions,
         users=users,
         ask_rebuild=phone.ask_rebuild,
         say=chat.event,
         net_nudge=net_nudge)
    # ...and the Docker tab's container verbs (containers.py) the same.
    give(containers,
         dial=lambda p: prefs.get(p)["devbuild"],
         users=users,
         ask_rebuild=phone.ask_rebuild,
         net_nudge=net_nudge,
         ports_local=nodes.ports_local_on,
         ctr_spark=nodes.ctr_spark)
    # One nginx per node, from the nginx tab: its records here, the
    # container through containers.py, and the node's own view of its ports.
    imagecheck.configure(state=STATE, write_json=write_json, devapp_module=devapp)
    vms.configure(state=STATE, write_json=write_json, node=nodes.node, node_list=nodes.node_list,
                  job_add=nodes.job_add, audit=db.audit, prefs_get=prefs.get, nodes_rev=nodes.rev,
                  enroll_script=nodes.enroll_script,
                  node_retire=lambda by, nid: nodes.node_state(by, nid, "retired"),
                  node_mark=nodes.node_vm_of, node_discard=nodes.node_discard, job_tail=nodes.job_tail, job_get=nodes.job)
    nodes.on_done("vm", vms.vm_done)
    # ...run as an administrator's, since the asks go to the administrators
    # alone and Allow is theirs: a device passed through lands.
    give(phone, vm_runner=lambda project, req, by: _vm_do(f"session:{project} (allowed by {by})", project, dict(req, _admin=True), True))
    # A session's aerie tool install (toolchains.session_install): the catalog's
    # entry for a name, the packs kept here, the add at the index's pin and the
    # ask on the bell are this file's to hand over.
    give(toolchains,
         pack_entry=_catalog_pack,
         pack_have=toolpacks.packs,
         pack_add=_pack_from_catalog,
         pack_ask=phone.ask_pack)
    # Allow installs it on the node the ask names, as the person who allowed
    # it, the session named beside them on the job; a pack kept on the way is
    # the session's, allowed by them, as it was. An administrator's Allow, so
    # a pack that needs root may be kept.
    give(phone, scheduler=spaceschedules.allowed, suites_runner=nodes.suites_allowed)
    give(phone,
         pack_runner=lambda project, held, by: toolchains.session_do(
             held, f"user:{by} (for session:{project})", pack_by=f"session:{project} (allowed by {by})", may_root=True))
    give(devapp, nginx_routes=lambda nid: nginxproxy.record(nid).get("routes") or [])
    # The scanners read trees: a repository, or a space with none (its
    # folder). A space of repositories is its repositories, scanned each
    # under its own name, so its key (hello-2 beside the repository hello)
    # is never listed as a tree of its own.
    def scanned(names):
        return [p for p in names if not (repos.registry.is_repos(p) and repos.members(p))]
    scanners.configure(state=STATE, write_json=write_json, node_list=nodes.node_list,
                       node_name=lambda nid: (nodes.node(nid) or {}).get("name") or nid,
                       project_nodes=lambda: {p: nid for p, nid in (nodes.project_nodes() if nodes.project_nodes else {}).items()
                                              if p in scanned([p])},
                       project_names=lambda: scanned(list(prefs.all_projects(WORKSPACE))),
                       job_add=nodes.job_add, job_state=_job_state,
                       next_after=schedules.next_after, cron_words=schedules.words)
    give(findings, STATE_REPORTS=scanners.report_files)
    # A DNS-01 challenge's record goes through the Cloudflare API token Settings
    # holds.
    give(nginxproxy, cf_token=lambda: settings.secret("cf_api_token"))
    # ...and put on a node the moment it enrolls when the Enroll dialog asked
    # for it (config.nginx), so a box runs the script and nginx appears.
    # The home tunnel the controller runs itself (tunnel.py): from the
    # settings, started at boot below when they say so.
    tunnel.configure(settings_mod=settings, dash_port=PORT)
    nodes.ON_ENROLL.append(lambda nid: nginxproxy.deploy(nid, containers, devactions, devapp)
                           if ((nodes.node(nid) or {}).get("config") or {}).get("nginx") else None)
    give(changelog, relinked=_changelog_relinked)
    # The Claude sign-in's verbs are signin.py's; the record of what each node
    # reported is claudegrant.py's.
    give(signin,
         nodes=None if NODES_DOWN else nodes,
         mint=users.mint_session)
    give(claudegrant, home_for=home_for)
    channel.configure(home_for=home_for)
    give(channel, sessions_seen=guards_watch)
    # A signing is a job on the project's node, of a build in its dist/.
    give(signing,
         ask_sign=phone.ask_sign, ask_keys=phone.ask_keys, owner_of=membership.owner_of, owner_name=membership.owner_name,
         may=users.may, uid_of=users.uid_of, release_status=releasesign.status,
         node_of=lambda name: prefs.get(name)["node"],
         node_refuses=lambda nid: nodes.agent_stale(nodes.node(nid)) if nid and not NODES_DOWN else "",
         job_add=nodes.job_add,
         file_path=workspace.file_path,
         # What needs a jdk or build-tools is a sign-key job on that node too, waited
         # for (signing._on_node): the controller runs no keytool or apksigner.
         node_get=nodes.node,
         job_get=nodes.job,
         job_cancel=nodes.job_cancel,
         node_tools=toolchains.node_has)
    give(phone,
         signer=signing.start,
         releaser=_releaser,
         release_editor=_release_editor,
         release_remover=_release_remover,
         release_withdrawer=_release_withdrawer,
         keymaker=signing.change,
         release_signer=releasesign.sign_now)
    give(artifacts, sign_routes=signing.routes_held)
    # The Nodes tab's verbs are nodes.verb's, and these are what they compose
    # with (a runner's forge and token, a daemon probe, Claude Code's update).
    nodes.configure_verbs(vmtemplate=vmtemplate, forges=forges, devapp=devapp,
                          runner_store=runners, workspace=workspace,
                          project_prefs=prefs.get, may_push=projects.may_push,
                          no_node_advice=no_node_advice, turns_of=node_turns,
                          working_on=lambda nid: node_turns(nodes.node(nid) or {"id": nid})["working"],
                          project_names=lambda: sorted(prefs.all_projects()))
    version.configure(workspace=WORKSPACE, state=STATE, write_json=write_json,
                      roadmap_mod=roadmap, bugs_mod=bugs, changelog_mod=changelog,
                      tell_fn=notify.tell, tmux_name_fn=tmux_name,
                      )
    give(changelog, component_dir=version._sub)
    # Whether what the changelog owes refuses a release or goes out with it said:
    # the repository's Releases setting.
    give(version,
         readiness=releasesign.readiness, unstartable=releasesign.unstartable, releaser=_releaser,
         ask_release=phone.ask_release, owner_of=membership.owner_of, owner_name=membership.owner_name,
         git_env=projects._git_env, may_push=projects.may_push,
         release_gate=lambda p: prefs.get(p).get("release_gate", "refuse"),
         # The catalog's newest signed index this controller holds, read fresh where
         # the catalog answers: a release carrying an older config/catalog-floor is
         # refused until the floor moves to it.
         catalog_made=lambda: str((catalogindex.index(settings.get("catalog_url") or None).get("index") or {}).get("generated") or ""),
         rehearsed=lambda project, sha, workflow="release-rehearsal.yml": forgeaccess.rehearsed(project, sha, workflow),   # imported below
         owes=lambda project, wants: forgeaccess.owed(project, wants))
    # What each of a release's files is for, over its notes.
    give(forgerelease, files_setting=lambda p: (prefs.get(p).get("files_table", True), prefs.get(p).get("files") or []))
    forgerelease.configure(state=STATE, workspace=WORKSPACE, write_json_fn=write_json)
    # What an account was last answered is its to be handed only while who may
    # see what is as it was then: each account's rights (not the accounts'
    # file, which a sign-in writes), the roles and the spaces' owners.
    lastread.configure(state=STATE, write_json_fn=write_json,
                       stamp=lambda: users.grants_stamp() + "/" + "/".join(
                           str(_mtime(STATE / f)) for f in ("roles.json", "project-owners.json", "invites.json")))
    give(releasesign, ask_release_sign=phone.ask_release_sign, owner_of=membership.owner_of, owner_name=membership.owner_name)
    releasesign.configure(state=STATE, workspace=WORKSPACE, write_json_fn=write_json,
                          projects=lambda: sorted(d.name for d in WORKSPACE.iterdir()
                                                  if d.is_dir() and not d.name.startswith(".")),
                          # The workflow that signs a release's list of files, started once its APK
                          # is attached: the dispatch a rehearsal's start makes (forgeaccess, below).
                          dispatch=lambda project, wf, ref, inputs: forgeaccess.dispatch(project, wf, ref, inputs))
    releasefiles.configure(state=STATE, workspace=WORKSPACE, write_json_fn=write_json, said_fn=_release_complete)
    # The briefing says what a session may move the version by, with the rest
    # of the project's dials (preamble.dials_line).
    give(preamble, version_policy=version.policy)
    version.configure_verbs(PANEL=version_payload, GIT_ENV=users.git_env, CREDS_ENV=projects._git_env,
                            MAY_PUSH=projects.may_push, SESSIONS=sessions_anywhere,
                            FORGE=forgerelease.publish, MADE=_release_made, UNSEALED=releasesign.unstartable,
                            AUDIT=lambda *row: None if NODES_DOWN else db.audit(*row))
    # The coding agents on the nodes (nodeagents.py): what each node's store
    # holds of them, and the one way any is installed there, which is its
    # pack's toolchain job on an administrator's press.
    if not NODES_DOWN:
        nodeagents.configure(nodes_module=nodes, node_sessions=node_tmux_sessions,
                             tmux_base=tmux_base, toolchains_module=toolchains, audit=nodes.audit)
    # Every account's sessions on a project, for its settings dialog, and an
    # administrator ending one (projsessions.py): the rows the Sessions card is
    # made from, and its kill.
    projsessions.configure(sessions=lambda: tmux_sessions() + node_tmux_sessions(),
                           live_sessions=lambda: tmux_sessions(kept=True) + node_tmux_sessions(),
                           base=tmux_base, owner=tmux_owner, accounts=account_names,
                           owner_name=users.owner_name, end=end_session)
    give(projsessions, BEHIND=session_behind)
    # The code map, built for a project the moment it exists (mapping.py): the
    # same command a session runs by hand, started in the background by the
    # create paths, and the one thing a Claude session on a new project waits for.
    mapping.configure(workspace=WORKSPACE,
                      codemap=Path(__file__).resolve().parent.parent / "lib" / "codemap.py")
    # Every project's .bb-map/ out of its git, once, beside the start.
    threading.Thread(target=mapping.exclude_all, daemon=True).start()
    projects.configure(run=run, workspace=WORKSPACE, agent_keys=agent_keys,
                       gh_authed=gh_authed, ensure_deploy_alias=ensure_deploy_alias,
                       project_name=PROJECT_NAME,
                       state=STATE, home=os.environ.get("BUILDER_HOME", str(Path.home())),
                       write_json=write_json,
                       after_create=mapping.start)
    # The session network reaches the containers of the projects a project reads.
    give(devapp, reads_of=prefs.reads_trees)
    forgeaccess.configure(state=STATE, write_json=write_json, target=projects.forge_target, prefs_get=prefs.get)
    # A space's own token's expiry, as its host says when measured.
    give(forgeaccess,
         on_measured=lambda p, when: connections.expires("git", p, when) if gitcreds.own_line(p) else None,
         wants_of=version.host_wants)
    give(preamble, forge_line=forgeaccess.briefing)
    give(projects, token_changed=forgeaccess.token_changed)
    give(devapp,
         hosts_of=lambda p: (prefs.get(p) or {}).get("hosts") or [],
         reaches_of=prefs.reaches_on)
    # ...and what the create dialog's follow-ups and a space's pin need.
    give(projects,
         lock=_state_lock,
         take_on=users.take_on,
         held=nodes.workspace_held,
         set_prefs=lambda name, **kw: prefs.set_prefs(name, workspace=WORKSPACE, **kw),
         brief_writer=brief.write,
         # A create that never took, and a project deleted for good, leave no owner,
         # owner role or account entry behind; the first its settings too.
         purged=lambda name: membership.forget_project(name, live=registry.live_dirs()),
         unmade=lambda name: (prefs.forget(name), projects.purged(name), repos.forget(name), schedules.space_forget(name)))
    gitrelay.configure(state=STATE, workspace=WORKSPACE,
                       push_record=lambda p: projects.load_push().get(p),
                       token_helper=projects.token_helpers, parse_url=forges.parse,
                       host_of=forges.host_of, git_env=projects._git_env)
    # The modules that keep something that grows read where from paths.py.
    for keeper in (workspace, gitview, logs, gitrelay):
        give(keeper, paths=paths)
    # What a space's environments deploy on a push and on a release.
    give(gitrelay, after_push=lambda project, refs, uid: _deploy_on(project, "push", refs, uid, _name_of_uid(uid) if uid else "", True))
    give(version, RELEASED=lambda project, tag, sha: _deploy_on(project, "release", {tag: sha}, "", "", False))
    # In this process a space's tree is a session's to write: every git the
    # version and release code asks goes through the guard.
    give(version, GUARD=gitview)
    pushscan.configure(state=STATE, write_json=write_json)
    bbrelay.configure(users=users, projects=projects, prefs=prefs, gitrelay=gitrelay, registry=registry,
                      WORKSPACE=WORKSPACE, STATE=STATE, phone=phone, pushscan=pushscan, forgeaccess=forgeaccess)
    give(phone, pusher=_push_approved)
    # ...and the Git view's Push reads the same way, asking in a confirm.
    give(gitview,
         SCAN=lambda project: gitrelay.run(project, str(WORKSPACE / project), "push", [], scan="only"),
         OKAY=pushscan.okay)
    hooks.configure(users=users, rules=rules, preamble=preamble, overlap=overlap, chat=chat, roadmap=roadmap, pending=pending,
                    turns=turns, nodes=nodes, seen_note=session_seen_note, turn_scope=turn_scope,
                    asking_set=asking_set, asking_clear=asking_clear, asked=projsessions.asked,
                    agent_state=agent_state_set, agent_conv=agent_conv_set, behind=session_behind_of,
                    heard_from=guards_heard, repos=repos)
    # The Doctor asks each Kubernetes cluster kept again, and says one that does
    # not answer or whose certificate ends soon.
    give(doctor,
         extra=lambda: [*clusters.doctor(), *tls.doctor_lines(settings.get),
                        *catalogindex.doctor_lines(settings.get("catalog_url") or None),
                        *roothooks.doctor_lines(), *statefile.doctor_lines()])
    doctor.configure(run=run, wait_for_boot=lambda: (wait_for_boot(), wait_for_nodes()),
                     runner_named=lambda nid, slot: (
                         (nodes.node(nid) or {}).get("name") or "",
                         re.sub(r"^[a-z]+://[^/]+/|\.git$|/$", "",
                                ((nodes.runners_of(nodes.node(nid) or {}).get(slot) or {}).get("url") or ""))))
    # A node dialing in after silence re-asks the doctor now rather than in up
    # to half an hour: after a reboot the card kept saying no node could run a
    # session long after they were all back.
    give(nodes,
         came_back=lambda nid: (threading.Thread(target=doctor.refresh, name="doctor-after-hello",
                                                 daemon=True).start(),
                                # ...and a retired node's directory on the store it reaches.
                                threading.Thread(target=toolchains.retired_clean_due, name="store-clean",
                                                 daemon=True).start()),
         # A retired node's directory goes off the stores it used with it.
         was_retired=lambda nid: threading.Thread(target=toolchains.retired_clean_due, name="store-clean",
                                                  daemon=True).start(),
         # The Docker tab's first pick is derived from where the projects are bound.
         # A job of a container written for a project is that project's.
         job_owner=lambda j: devapp.owner_of(j.get("project") or "",
                                            (j.get("spec") or {}).get("instance") or devapp.MAIN),
         project_nodes=lambda: {p: (v or {}).get("node") or ""
                                for p, v in prefs.all_projects(WORKSPACE).items()})
    give(devapp,
         all_project_nodes=lambda: {p: (v or {}).get("nodes") or []
                                    for p, v in prefs.all_projects(WORKSPACE).items()})
    ftp.configure(state=STATE, workspace=WORKSPACE, write_json=write_json, users=users,
                  audit=lambda who, act, target, params: db.audit(who, act, target, params),
                  project_node=lambda p: prefs.get(p)["node"] or "",
                  ask_hello=lambda nid: None if NODES_DOWN else nodes.ask_hello(nid),
                  node_info=lambda nid: None if NODES_DOWN else _ftp_node(nid), mfa=mfa)
    give(ftp, locked_out=projects.locked_out)   # a lock makes the files read-only through every door
    give(nodes,
         ftp_for=ftp.for_node,
         # The node's nginx container, for its log stream: named only where the nginx tab put one.
         nginx_for=lambda nid: nginxproxy.container_name(nid) if nginxproxy.deployed(devapp, nid) else "")
    give(devapp, redact=diag.redact)   # docker.log carries argvs and output tails
    wssync.configure(workspace=WORKSPACE, nodes_module=nodes, bound_nodes=_sync_bound, audit_fn=db.audit)
    wssync.configure_projects(lambda: list(prefs.all_projects()))
    wssync.configure_reads(prefs.reads_trees)
    snapshots.configure(workspace=WORKSPACE, days=lambda p: prefs.get(p)["snapshot_days"],
                        names=lambda: [p for p in prefs.all_projects() if (WORKSPACE / p).is_dir()],
                        audit_fn=lambda *row: None if NODES_DOWN else db.audit(*row))
    # A synced node writes the transcripts of the projects it holds and nothing
    # else: bound to it, never one it only reads.
    claudesync.configure(workspace=WORKSPACE, held=lambda nid: wssync.bound_projects(nid))
    reports.configure(write_json=write_json, state=STATE, redact=diag.redact,
                      build=lambda: image_stamp().get("version") or image_stamp().get("rev") or "")
    # A report says which node its project builds on, and clearing them all is
    # audited like every other mutation.
    give(reports,
         node_name=lambda p: ((nodes.node(prefs.get(p)["node"]) or {}).get("name", "")
                              if prefs.get(p)["node"] and not NODES_DOWN else ""),
         audit=db.audit)
    diag.configure(image_stamp=image_stamp, uptime=uptime, doctor_payload=doctor.payload,
                   settings=settings, nodes=nodes, db=db, log_dir=logs.log_dir,
                   plugins=plugins, users=users, reports=reports, state_dir=lambda: STATE, tunnel=tunnel)
    devices.configure(users=users.load)
    profiletab.configure(devices=devices, logins=logins, reach=reach, mfa=mfa, audit=db.audit,
                         two_factor_required=lambda u: roles.two_factor_required(u),
                         cert_key=lambda: tls.key_words(tls.key_pin()),
                         smb_shares=lambda uid: None if NODES_DOWN else nodes.smb_shares_for(uid))
    releasecheck.configure(version=lambda: image_stamp().get("version") or "", bare_metal=lambda: BARE_METAL,
                           window=lambda: (str(settings.get("update_window") or ""), int(settings.get("update_hour") or 4)),
                           apply=lambda v: _update_in_window(v), waiting=_slot_waits,
                           # The release channel: the one picked, else a dev build
                           # follows the dev builds.
                           channel=lambda: settings.channel_picked() or ("dev" if "-dev." in (image_stamp().get("version") or "") else "normal"),
                           # An update this install went back from: the installer's
                           # note of it, AerieOS's own word, and the release its last update named.
                           went_back=count.went_back, fell_back=lambda: str(_own_os().get("fell_back") or ""),
                           tried=_update_tried,
                           # Whether this install could check a release at all: its signer lines.
                           signers=apps.signers)
    # This install counted (count.py): its edition, the switch, and whether
    # this boot went back from an update, as the machine's own node says it.
    count.configure(state=STATE, version=lambda: image_stamp().get("version") or "",
                    edition=lambda: "os" if _own_os().get("version") else "bare" if BARE_METAL else "workshop",
                    on=lambda: settings.get("count_install") is not False,
                    fell_back=lambda: bool(_own_os().get("fell_back")))
    give(nodes, update_asked=lambda tag: count.update_asked(tag or releasecheck.newer()))
    checks.configure(state=STATE, settings_mod=settings,
                     last={"images": imagecheck.last_at,
                           "catalog": lambda: int(toolchains._tc_checked or 0)},
                     run={**({"release": lambda: (releasecheck.check(), checks.stamp("release"))} if BARE_METAL else {}),
                          "images": imagecheck.check,
                          "catalog": lambda: toolchains.start_job("check", [p["name"] for p in toolchains.TOOLCHAINS], auto=True)})
    # What an earlier draft update fetched: the slot has taken it by now.
    shutil.rmtree(Path(STATE) / "os-draft", ignore_errors=True)
    give(nodes, keep_versions=lambda: int(settings.get("os_keep") or 0))
    held.configure(state=STATE, bare_metal=lambda: BARE_METAL, write_json_fn=write_json)
    firstboot.configure(state=STATE, write_json_fn=write_json, users_mod=users, settings_mod=settings, hold_first_fn=held.arm_first)
    osinstall.configure(nodes=nodes)
    if BARE_METAL:
        try:
            _fb = firstboot.apply()
            if _fb:
                print(f"dashboard: a prepared configuration from the stick: {len(_fb['done'])} applied, "
                      f"{len(_fb['waiting'])} waiting, {len(_fb['failed'])} not applied (the Nodes page says which)", flush=True)
        except Exception as e:                                # noqa: BLE001 (a start must not fail on this)
            print(f"dashboard: the stick's prepared configuration was not applied: {e}", flush=True)
        # The catalog's mirror the stick carries, handed over by
        # the boot: imported once per mirror, as Import under Controller settings.
        _cm = os.path.join(os.environ.get("AERIE_OS_RUN", "/run/aerieos-os"), "firstboot", "catalog-mirror.tar.gz")
        if os.path.isfile(_cm):
            try:
                _r = catalogmirror.take_file(_cm, time.time())
                if not _r.get("same"):
                    print(f"dashboard: the stick's catalog mirror: {_r.get('error') or 'imported, ' + str(_r.get('packs')) + ' entries'}", flush=True)
            except Exception as e:                            # noqa: BLE001 (a start must not fail on this)
                print(f"dashboard: the stick's catalog mirror was not imported: {e}", flush=True)
    fileexplorer.configure(node=lambda nid: nodes.node(nid), host=lambda nid: nodes.route_host(nid), key=lambda nid: nodes.screen_key(nid),
                           audit=lambda who, what, detail, params: db.audit(who, what, detail, params),
                           connect=lambda *a, **k: termws.relaytls().connect(*a, **k),
                           subject=lambda what, nonce: termws.relaytls().subject(what, nonce))
    give(move,
         checkpoint=db.checkpoint,
         unseal=signing.unseal,
         install_landed_key=lambda key, state_dir: installkey.landed(key, state_dir))
    move.configure(state=STATE, workspace=WORKSPACE, secrets_dir=os.environ.get("AERIE_SECRETS_DIR", ""), write_json_fn=write_json,
                   seal_fn=signing.seal, open_fn=signing.open_with, state_version_fn=stateversion.current,
                   build_version_fn=lambda: image_stamp().get("version") or "",
                   install_key_fn=lambda: signing.MASTER or b"", store_paths_fn=lambda: {k: str(paths.of(k)) for k in paths.KINDS},
                   page_url_fn=_page_url, node_ids_fn=lambda: [n["id"] for n in nodes.node_list() if n.get("kind") == "agent" and n.get("state") != "retired"],
                   bare_metal_fn=lambda: BARE_METAL,
                   node_name_fn=lambda nid: (nodes.node(nid) or {}).get("name") or nid,
                   audit_fn=lambda who, what, detail: db.audit(who, what, "", detail))
    # The configuration backed up onto the machine's pools and found again at a
    # first run (backup.py): the move's bundle under a password's key.
    backup.configure(state=STATE, bundle_fn=move.write_bundle, restore_fn=move.restore, manifest_fn=move.read_manifest,
                     password_fn=lambda: settings.secret("backup_password") or "", dirs_fn=_backup_dirs,
                     version_fn=lambda: image_stamp().get("version") or "", state_version_fn=stateversion.current, write_json_fn=write_json,
                     host_fn=lambda: socket.gethostname(), bare_metal_fn=lambda: move.bare_metal())
    give(nodes,
         move_for_node=move.for_node,
         move_here=move.node_here,
         move_armed=move.armed,
         install_id_seen=_install_id_seen)
    give(move, place_deploy_keys=_place_deploy_keys)
    give(nodes, install_id_kept=_install_id_kept)
    # ...a node enrolled at the home tunnel's public hostname kept on it, with no
    # pin (the hostname's certificate is the tunnel's): the tunnel's settings
    # came with the bundle, so the hostname reaches this controller now. Any
    # other node keeps the address it knocked at, which reached this controller,
    # and pins the certificate it met there: the page's public name may
    # be the tunnel's, whose edge never serves this controller's certificate.
    give(move, tunnel_host=lambda nid: nodes.tunnel_host(nodes.node(nid) or {}))
    give(channel,
         moved_answer=lambda nid: ({"answer": move.answer_for(nid), "url": move.node_url(nid, ""), "pin": ""} if move.tunnel_host(nid)
                                   else {"answer": move.answer_for(nid), "url": "", "pin": ""}))
    apps.configure(state=STATE, version=lambda: image_stamp().get("version") or "",
                   setting=settings.get, write_json=write_json, audit=db.audit,
                   container=lambda: not BARE_METAL, registry_digest=imagecheck.remote_digest)


def main():
    if _COV_OUT:
        _cov_start()
    wire()
    # No accounts is a normal first boot, not a failure. It used to be one:
    # the owner came from DASHBOARD_AUTH and the dashboard refused to start
    # without it, which put a password in the container's environment, where
    # it is visible to anything that can read the template, stays readable
    # forever, and is the one credential that opens a shell on this box.
    #
    # It is the first-run screen instead, and until somebody claims the
    # container that is the only page it serves. Nothing else is reachable
    # unauthenticated, which is the property the old refusal was protecting.
    # State files that are there and cannot be read: each is read as
    # empty by its loader, and no save writes over one (statefile.write_json
    # refuses), so a copy of each is kept beside it, the log names them and
    # the Doctor says which until they are mended.
    # The same keeper as a file that goes bad while this runs, so a
    # loader reading it next keeps no second copy.
    for _name, _why in statefile.unreadable(STATE):
        statefile.keep_unreadable(os.path.join(STATE, _name), _why)
        statefile.note_unreadable(os.path.join(STATE, _name), _why)
    if users.unreadable():
        print(f"dashboard: {users.unreadable()}: nobody can sign in and no first account is offered "
              "until it is mended or put back from /config/backups", file=sys.stderr, flush=True)
    elif not users.all_users():
        print("dashboard: no accounts yet; the first page served will ask "
              "you to make the owner. Do it now: until you do, whoever "
              "reaches this port can.", flush=True)
    layout.prune_claude_tabs()
    # Space jobs that waited behind another when the controller last stopped
    # were never started: said on the Spaces page, their claims taken back.
    with contextlib.suppress(Exception):                    # noqa: BLE001 (tidying never holds the start)
        _dropped = projects.dropped_at_restart()
        if _dropped:
            print(f"dashboard: not started before the restart, and to press again: {', '.join(_dropped)}", flush=True)
    # The JSON stores' numbered migrations past /config's stamp, here,
    # once every module is configured: one needs project_list to answer,
    # which at import it could not. The gate at the top took the copy.
    migrated = stateversion.migrate(STATE, {"state": STATE, "workspace": WORKSPACE,
                                            "project_names": lambda: project_names(users.ALL), "sql": db.script,
                                            "sql_applied": db.applied})
    # The packs were read before the migrations ran; one that changed what is
    # kept (a carried agent made the catalog's entry) is read again, or the
    # Library would show the record as it was until the next start.
    if migrated:
        toolchains.refresh_packs()
    # ...and what one of them asked to be sealed once more under today's
    # install key (a new seal format), sealed now rather than at the next start.
    if _sealed := installkey.settle(asked_only=True):
        print(f"dashboard: sealed {_sealed} secret(s) again, as a migration asked", flush=True)
    # ...and, on every start, the owner roles of projects that are gone for
    # good or never were (a clone that failed, a folder purged by
    # hand), once the migrations have given the ones they give.
    try:
        membership.prune_gone(registry)
    except Exception as e:                                            # noqa: BLE001
        print(f"[dashboard] owner roles of gone spaces not pruned: {type(e).__name__}: {e}", flush=True)
    # The agent packs a test is handed; none on any install.
    _keep_fixture_agents()
    # Daemons: these loops must die with the server, not hold it open.
    doctor.start()
    idle.start()
    # The seed file once, before the first look at the release.
    try:
        if seeded := apps.seed(settings.set_many):
            print(f"dashboard: seed.json applied: {seeded}", flush=True)
    except Exception as e:  # noqa: BLE001 (a seed never keeps the dashboard from starting)
        print(f"dashboard: seed.json not applied: {e}", flush=True)
    if "apps" not in featuresoff.off():
        apps.start()          # the apps from this controller's release, a while after the start, then daily
    threading.Thread(target=_compat_loop, name="compat", daemon=True).start()
    threading.Thread(target=log_sweep_loop, name="log-sweep", daemon=True).start()
    # The archive's first pass a minute in, not an hour: a controller
    # restarted more often than hourly would otherwise never take one.
    _first = threading.Timer(60, _archive_conversations_safely)
    _first.daemon = True
    _first.start()
    threading.Thread(target=_kube_watch_loop, name="kube-watch", daemon=True).start()
    if BARE_METAL and "internet" not in featuresoff.off():
        releasecheck.start()      # a newer release, asked of GitHub a while after the start, then daily
        backup.start()            # a copy of the state onto the pools after every change
    if "internet" not in featuresoff.off():
        count.start()             # this install counted: the release it runs, weekly, and nothing that names it
    artifacts.start()         # every project's dist/ to its newest builds, every few minutes
    if not NODES_DOWN:
        threading.Thread(target=_room_loop, name="room", daemon=True).start()
        threading.Thread(target=_schedules_loop, name="schedules", daemon=True).start()
        threading.Thread(target=_reach_loop, name="reach", daemon=True).start()
    threading.Thread(target=_move_loop, name="move", daemon=True).start()
    db.start_folding()        # the write-ahead log folded into the database every minute
    if not NODES_DOWN:
        with contextlib.suppress(Exception):   # noqa: BLE001 (a sign-in found again is a kindness, never a start that fails)
            signin.resume()       # a sign-in still going on a node is its account's flow again
    ciwatch.start()           # a project's CI, once a day
    releasesign.start()       # a release's unsigned APK, signed on its node
    releasefiles.start()      # a release's files checked against its list
    if "tunnel" not in featuresoff.off():
        tunnel.apply()        # the home tunnel, where the settings say so
    # The dashboard's own TLS as the settings say, and the
    # install's own certificate in every mode, which a node's channel is
    # pinned to: made at the first start, loaded here, and
    # remade over the same key a month before it ends by this loop, which
    # asks Let's Encrypt again for the name's as well.
    with contextlib.suppress(Exception):                 # noqa: BLE001 (http is the fallback, said on the Doctor)
        tls.apply(settings.get, names=_tls_names())
    # ...and its key's pin on the console at every start, the
    # same the Enroll dialog's command carries, so a person enrolling a node
    # can see the page they copied it from is this controller's.
    if (_pin := tls.key_pin()):
        print(f"dashboard: this controller's key is {_pin}; the Enroll dialog's command names the same", flush=True)

    def _tls_loop():
        while True:
            time.sleep(6 * 3600)
            try:
                if tls.own_due():
                    tls.apply(settings.get, names=_tls_names())
                if tls.mode_of(settings.get) == "acme" and tls.renew_due():
                    _tls_issue()
            except Exception as e:                       # noqa: BLE001 (the loop outlives one bad round, and says it)
                print(f"dashboard: its own certificate was not renewed this round, and is tried again in six hours: "
                      f"{type(e).__name__}: {e}", flush=True)
    threading.Thread(target=_tls_loop, name="tls-renew", daemon=True).start()
    if toolchains.AUTOCHECK:
        threading.Thread(target=toolchains.versions_loop, daemon=True).start()
    # The copies the nodes hold, looked at here on a timer and announced when
    # they moved, so a node need not keep asking.
    threading.Thread(target=wssync.look_loop, name="sync-look", daemon=True).start()
    if imagecheck.AUTOCHECK and "image-updates" not in featuresoff.off():  # every container's registry images, weekly
        threading.Thread(target=imagecheck.check_loop, name="image-check", daemon=True).start()
    # The ACME renewals of the nginx page's certificates, thirty days
    # before a pair ends, whatever the image checks are set to: started under
    # their switch, turning image updates off stopped every renewal without a
    # word and the certificates ran out some ninety days later.
    threading.Thread(target=nginxproxy.renew_loop, args=(containers, devactions, devapp),
                     name="nginx-acme", daemon=True).start()
    # The port taken before the start is counted as one: a start that cannot
    # have it ends here, having come up as nothing, and the start after it
    # is not held for a shutdown that was not clean. Read after the bind,
    # nothing is answered until serve_forever below.
    srv = Server(("0.0.0.0", PORT), Handler)
    # A bare-metal install's start held or not, read now, and
    # the clean-shutdown marker written when the service stops it cleanly.
    if BARE_METAL:
        h = held.boot()
        if h.get("held"):
            print(f"dashboard: the start is held: {'; '.join(h.get('why') or [])}", flush=True)

        def _on_term(signum, frame):
            del signum, frame
            # The log folded first: a stop leaves the database file
            # whole, with nothing for the next start to recover.
            with contextlib.suppress(Exception):
                db.fold()
            held.shutdown_clean()
            raise SystemExit(0)
        signal.signal(signal.SIGTERM, _on_term)
    srv.serve_forever()


if __name__ == "__main__":
    main()
