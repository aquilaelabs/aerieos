"""Behind `aerie login --flow` and `--out` for every coding agent that says
how it signs in: its sign-in run for the page.

One driver for all of them, the shipped agents and the ones a tool pack
brings: each describes its sign-in as data (its row in the agents' table,
or agent.signin.flow in its pack's manifest, held to plain words by
toolpacks.py), and this runs the program under a terminal of its own, wide
enough that a long link stays on one row, and works its screens from that:

  answers      what it asks along the way: the words a screen shows, and
               the key or short word typed there, Enter after it
  url          how the link it prints starts (one way, or one of a few)
  prompt       the words it waits at for the code the provider's page hands
               back, which is read from this flow's own terminal and typed
  code_after   or the words a one-time code follows, for a flow where the
               person types the code on the provider's page
  kept         the file under the account's home whose arrival says the
               account is signed in, which ends the flow
  ends         "exit" for a program that ends itself once signed in: the
               flow then waits for it and is signed in when it exits clean
  refused      the words it shows when it does not take the code, so the
               flow ends then, in its words, and not after a wait
  logout       its own sign-out command; or
  forget       the keys a sign-out takes out of the kept file, for a
               program with no sign-out of its own; with neither, a
               sign-out removes `kept`

What goes up the job's log is this driver's lines and never the program's
screen: the link on one line, a one-time code on another, and the words the
controller's sign-in card waits for (signin.py FLOW). The code that comes
down is typed into the program and not echoed, so the log never holds it.
A program that stays up is ended once its sign-in is kept: what it asks
after that (a color scheme, terms, a folder's trust) is the person's own to
answer, in their first session.

    login-flow.py has AGENT       exit 0 when AGENT describes a sign-in here
    login-flow.py in AGENT        run the flow in HOME
    login-flow.py out AGENT       sign out in HOME
    login-flow.py product AGENT   what a person reads its program as
    login-flow.py here AGENT      exit 0 when its program is on the PATH
    login-flow.py terminal AGENT  its own sign-in command, in this terminal
"""
import contextlib
import fcntl
import os
import re
import select
import shutil
import signal
import struct
import subprocess
import sys
import termios
import time

import agentids
import dash
import product

HERE = os.path.dirname(os.path.abspath(__file__))
# The terminal the program draws on: wide, so a link is one row of it.
ROWS, COLS = 50, 2000
# Escape sequences taken out of what a screen says: a title or a link's
# target (OSC), a color or a move (CSI), and the short ones.
OSC = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
CSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
SHORT = re.compile(r"\x1b[()][0-9A-Za-z]|\x1b[@-Z\\^_=>]")
# How long the screen is quiet before a link on it is taken as whole, how
# long the program has after a code to keep the sign-in, and the flow's own
# limit (the job's is a little longer). AERIE_FLOW_KEEP_S is the suite's seam.
QUIET_S, KEEP_S, LIMIT_S = 0.6, float(os.environ.get("AERIE_FLOW_KEEP_S") or 120), 880
# How much of its screen's bytes is kept to read: a link and the screens
# around it many times over, and no more however long it draws.
KEEP_CHARS = 120000


def say(msg):
    sys.stdout.write(f"[aerieos] {msg}\n")
    sys.stdout.flush()


def readers():
    """login-list.py, which holds the one reading of who signs in how."""
    return dash.load_path("login_list", os.path.join(HERE, "login-list.py"))


def flows():
    """{agent: its row} for every coding agent in this bundle that
    describes a sign-in's flow."""
    return readers().signins()


def visible(raw):
    """What a screen's bytes say, the escapes out of them."""
    return SHORT.sub("", CSI.sub("", OSC.sub("", raw)))


def squash(text):
    """Words as they are compared: no spaces (a screen may draw a gap as a
    move, not a space) and no case."""
    return re.sub(r"\s+", "", text).lower()


def link_in(raw, prefix):
    """The longest link in `raw` that starts as the pack says (one way, or
    one of a few), or "": the one a terminal link carries whole, or the one
    drawn on one wide row."""
    ways = prefix if isinstance(prefix, list) else [prefix]
    got = [m for p in ways for m in re.findall(re.escape(p) + r"[^\s\x1b\x07\"'<>]*", raw)]
    return max(got, key=len) if got else ""


def code_in(text, after):
    """The one-time code that follows the words `after` on the screen."""
    flat = re.sub(r"\s+", " ", text)
    at = flat.lower().rfind(after.lower())
    if at < 0:
        return ""
    m = re.search(r"(?<![A-Za-z0-9-])([A-Z0-9]{4,12}(?:-[A-Z0-9]{3,12}){0,3})(?![A-Za-z0-9-])", flat[at + len(after):at + len(after) + 160])
    return m.group(1) if m else ""


# What is taken out of a screen's last words before they are said: control
# characters (a field echoes with backspaces) and a spinner's glyphs.
NOISE = re.compile(r"[\x00-\x1f\x7f\u2800-\u28ff]+")


def last_words(text, code=""):
    """What a screen said last, as a sentence a person can read: its
    escapes, control characters and spinner out, and never the code that
    was typed into it."""
    words = re.sub(r"\s+", " ", NOISE.sub(" ", visible(text))).strip()
    if code:
        words = words.replace(code, "(the code)")
    return words[-240:]


def kept_now(path):
    try:
        return os.path.getsize(path) > 0
    except OSError:
        return False


def kept_stamp(path):
    """What says the file a sign-in is kept in is another than it was: the
    name itself (a new file put in its place, or a link) and what it leads
    to (written through a link to its opened copy). None for no file."""
    try:
        own, led = os.lstat(path), os.stat(path)
    except OSError:
        return None
    return (own.st_ino, own.st_mtime_ns, led.st_ino, led.st_mtime_ns, led.st_size)


def end(proc):
    """The program ended, its whole group: asked, then made to."""
    for sig, wait in ((signal.SIGTERM, 3), (signal.SIGKILL, 2)):
        if proc.poll() is not None:
            return
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, sig)
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=wait)


def sign_in(agent, a):
    flow = a["signin"]["flow"]
    home = os.environ.get("HOME") or ""
    name = a.get("name") or agent
    kept = os.path.join(home, flow["kept"])
    argv = [str(x) for x in a["signin"].get("login") or []]
    if not home or not argv:
        say(f"{name} has no sign-in to run here")
        return 1
    # A program that ends itself is asked whatever its file says: it knows
    # a sign-in that has run out, where a file left in place does not.
    by_exit = flow.get("ends") == "exit"
    stale = None
    if kept_now(kept) and not by_exit:
        # ...unless its own program says it is not signed in with that file
        # there (a sign-in its provider stopped taking, or kept under a
        # name the program no longer reads): "already signed in" then ended
        # the flow as done, and the page waited for an account for good
        # with no way to sign in. The sign-in is run, and what it keeps
        # takes the old file's place.
        if agentids.program_says(agent) is not False:
            say(f"already signed in to {name} here: sign out first to sign in as somebody else")
            return 0
        say(f"{name} does not take the sign-in kept here any more: signing in again")
        # ...and it is signed in when that file is another than this one.
        stale = kept_stamp(kept)
    if not shutil.which(argv[0]):
        say(f"{a.get('product') or name} is not installed on this machine: Install on {name}'s card in the Library, with this node picked, puts it here")
        return 1
    # The folder its sign-in is kept in is there before it writes one.
    with contextlib.suppress(OSError):
        os.makedirs(os.path.dirname(kept), mode=0o700, exist_ok=True)
    # ...and so is what the program wants standing before it reads or
    # writes a sign-in there (signin.present): without it a program may keep
    # the new sign-in under another name than the one waited for.
    agentids.stand(agent, home)
    # A folder of its own to start in, empty and the account's: a program
    # that asks about the folder it is in is asked about this one.
    where = str(product.found(os.path.join(home, ".cache"), "{slug}/signin"))
    os.makedirs(where, mode=0o700, exist_ok=True)
    arrived = lambda: kept_now(kept) and (stale is None or kept_stamp(kept) != stale)  # noqa: E731
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
    env = dict(os.environ, TERM="xterm-256color", COLUMNS=str(COLS), LINES=str(ROWS))
    env.update({str(k): str(v) for k, v in ((a.get("launch") or {}).get("env") or {}).items()})
    # What this flow tells the controller with afterwards is aerie's own to
    # hold: the program signing in has no use for it.
    for k in ("AERIE_TOKEN", "AERIE_AUTH_HEADER"):
        env.pop(k, None)
    # The code is typed into the program, never said back up the log.
    with contextlib.suppress(termios.error, OSError):
        attrs = termios.tcgetattr(0)
        attrs[3] &= ~termios.ECHO
        termios.tcsetattr(0, termios.TCSANOW, attrs)
    try:
        proc = subprocess.Popen(argv, stdin=slave, stdout=slave, stderr=slave, cwd=where, env=env, close_fds=True,
                                start_new_session=True, preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
    except OSError as e:
        os.close(master), os.close(slave)
        say(f"could not start {name}'s sign-in: {e}")
        return 1
    os.close(slave)
    signal.signal(signal.SIGTERM, lambda *_: (end(proc), sys.exit(1)))
    # `raw` is what its screen has said (the newest of it); `since`, what it
    # has said since the last thing typed into it, which is where the next
    # words to answer are looked for, so a screen drawn twice is answered once.
    raw = since = ""
    started = time.time()
    todo = [[squash(x["when"]), x.get("send", ""), 0.0] for x in flow.get("answers") or []]
    prompt, after = squash(flow.get("prompt") or ""), flow.get("code_after") or ""
    refused = squash(flow.get("refused") or "")
    link = code = typed_code = ""
    refused_at = 0.0
    link_at = sent_at = 0.0
    asked = False
    watch = [master, 0]
    try:
        while True:
            try:
                ready, _, _ = select.select(watch, [], [], 0.2)
            except (OSError, ValueError):
                break
            now = time.time()
            if master in ready:
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    chunk = b""
                if chunk:
                    said = chunk.decode("utf-8", "replace")
                    raw, since = (raw + said)[-KEEP_CHARS:], (since + said)[-KEEP_CHARS:]
            if 0 in ready:
                try:
                    typed = os.read(0, 8192)
                except OSError:
                    typed = b""
                if not typed:
                    watch = [master]              # nobody is left to type a code
                elif asked and not sent_at:
                    got = "".join(c for c in typed.decode("utf-8", "replace") if "!" <= c <= "~")[:2048]
                    if got:
                        with contextlib.suppress(OSError):
                            os.write(master, got.encode())
                            # Its field's echo of the code is read and put
                            # aside before Enter, so what the screen says
                            # after it starts with the program's answer.
                            until = time.time() + 0.5
                            while time.time() < until:
                                if select.select([master], [], [], 0.1)[0]:
                                    raw = (raw + os.read(master, 65536).decode("utf-8", "replace"))[-KEEP_CHARS:]
                            os.write(master, b"\r")
                        sent_at, since, typed_code = time.time(), "", got
                        say(f"the code is with {name}; waiting for it to keep the sign-in")
            if not by_exit and arrived():
                say(f"signed in to {name} on {os.environ.get('AERIE_NODE') or 'this machine'}")
                return 0
            text = visible(raw)
            flat, fresh = squash(text), squash(visible(since))
            # What it asks before the link, each answered once: typed when
            # its words have stood on the screen for a moment, so the
            # program is reading by then.
            for row in todo:
                when, send, at = row
                if when and when in fresh:
                    if not at:
                        row[2] = now
                    elif now - at >= QUIET_S:
                        with contextlib.suppress(OSError):
                            os.write(master, send.encode() + b"\r")
                        since = ""
                        todo.remove(row)
                    break
            if not link:
                got = link_in(raw, flow["url"])
                if got:
                    link_at = link_at or now
                    if now - link_at >= QUIET_S or (prompt and prompt in flat) or (after and code_in(text, after)):
                        link = got
                        say(f"open this link to sign in: {link}")
            if link and after and not code:
                code = code_in(text, after)
                if code:
                    say(f"then enter this code there: {code}")
            if link and prompt and not asked and prompt in flat:
                asked = True
                say("Paste code: the one that page gives you once you have signed in there")
            if proc.poll() is not None:
                # Ended by itself: signed in where it says so by its exit,
                # or where the file its sign-in is kept in is there.
                if (by_exit and proc.returncode == 0) or (not by_exit and arrived()):
                    say(f"signed in to {name} on {os.environ.get('AERIE_NODE') or 'this machine'}")
                    return 0
                break
            # It said it did not take the code: ended a moment later, once
            # it has said why.
            if sent_at and refused and not refused_at and refused in fresh:
                refused_at = now
            if (refused_at and now - refused_at > 1.0) or (sent_at and now - sent_at > KEEP_S):
                break
            if now - started > LIMIT_S:
                say("the sign-in was not finished in time")
                return 1
    finally:
        end(proc)
        with contextlib.suppress(OSError):
            os.close(master)
    # Why, in the program's own words: what its screen said last (after the
    # code, where one was typed).
    words = last_words(since if sent_at else raw, typed_code)
    say(f"{name} did not keep a sign-in" + (" after the code" if sent_at else "")
        + (f"; its screen last said: {words}" if words else ""))
    return 1


def sign_out(agent, a):
    flow = a["signin"]["flow"]
    home = os.environ.get("HOME") or ""
    name = a.get("name") or agent
    if not home:
        return 1
    argv = [str(x) for x in flow.get("logout") or []]
    if flow.get("forget"):
        # No sign-out of its own: what its settings remember of the sign-in
        # is taken out of them, and the settings stay.
        kept = os.path.join(home, flow["kept"])
        if os.path.islink(kept) and not os.path.exists(kept) and os.readlink(kept).startswith(readers().OPEN_DIR + "/"):
            # The node's link to a sealed copy that is not open: there is
            # nothing here to take the sign-in out of, and the seal is the
            # node's agent's to forget, which it does once this ends. The
            # link goes now, so the check that follows reads signed out
            # (left, it read as a sign-in waiting to be opened, and the
            # page went on saying signed in).
            os.unlink(kept)
            say(f"signed out of {name} on {os.environ.get('AERIE_NODE') or 'this machine'}")
            return 0
        if readers().forget(home, flow) != 0:
            say(f"{name}'s sign-in could not be taken out of {(flow['forget'].get('file') or flow['kept'])} in your home here")
            return 1
        say(f"signed out of {name} on {os.environ.get('AERIE_NODE') or 'this machine'}")
        return 0
    env = dict(os.environ)
    env.update({str(k): str(v) for k, v in ((a.get("launch") or {}).get("env") or {}).items()})
    if argv:
        if not shutil.which(argv[0]):
            say(f"{a.get('product') or name} is not installed on this machine, so there is no sign-in of its own to end")
            return 1
        try:
            got = subprocess.run(argv, cwd=home, env=env, timeout=90, check=False).returncode
        except (OSError, subprocess.SubprocessError) as e:
            say(f"{name}'s sign-out did not run: {e}")
            return 1
        if got != 0:
            return got
    # ...and the file its sign-in is kept in, which is the sign-in: a link to
    # a sealed copy goes the same way (the node's agent forgets the seal).
    # Any other file it keeps the same sign-in in goes with it.
    for rel in (flow["kept"], *(a["signin"].get("also") or [])):
        with contextlib.suppress(FileNotFoundError):
            os.unlink(os.path.join(home, rel))
    say(f"signed out of {name} on {os.environ.get('AERIE_NODE') or 'this machine'}")
    return 0


def main(argv):
    if len(argv) != 2 or argv[0] not in ("has", "in", "out", "product", "here", "terminal"):
        sys.stderr.write("usage: login-flow.py has|in|out|product|here|terminal AGENT\n")
        return 2
    a = flows().get(argv[1])
    if not a:
        return 1
    if argv[0] == "has":
        return 0
    if argv[0] == "product":
        print(a.get("product") or a.get("name") or argv[1])
        return 0
    words = [str(w) for w in a["signin"].get("login") or []]
    if argv[0] == "here":
        return 0 if words and shutil.which(words[0]) else 1
    if argv[0] == "terminal":
        # For a person at this machine's own terminal: the program asks and
        # they answer, with nothing of it read here.
        if not words:
            return 1
        agentids.stand(argv[1])
        try:
            return subprocess.run(words, check=False).returncode
        except OSError as e:
            sys.stderr.write(f"{words[0]}: {e}\n")
            return 1
    return sign_in(argv[1], a) if argv[0] == "in" else sign_out(argv[1], a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
