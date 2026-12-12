#!/usr/bin/env python3
"""The page a container serves when its build may not start on /config.

A start the state gate refuses (stateversion.py: a /config a newer build
wrote, one older than anything updates from, an update whose migration
failed and was put back) starts no dashboard, and a browser on the
dashboard's port met a dead port while the reason sat in the container's
log. This answers that port instead: every path, every method, with one
plain page that carries the refusal's own sentence and the way back, and
503, so nothing takes it for the dashboard.

    holding.py [STATE]        serve on DASHBOARD_PORT until STATE is one
                              this build starts on, then exit 75

It reads the sentence again for each request, so the page is true to
/config as it is now, and it looks every few seconds besides: once the
gate would let this build start (the copy put back, the note removed) it
ends with 75, a failure to be tried again, which a container with a
restart policy takes as its cue to boot, the dashboard this time. A
container without one stops, and is started by hand.

The container edition's alone. A bare-metal install goes back by itself
when a new release does not answer, and tells by whether anything answers
on the port, so nothing may answer there in the dashboard's place.

Standard library only, no script, no style sheet or picture fetched from
anywhere, and nothing of /config needed beyond what the gate itself reads:
a /config that cannot be read at all is said as that.
"""
import html
import http.server
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(HERE, "..", "lib"))
import product  # noqa: E402  (the product's name)
import stateversion  # noqa: E402

# How often the state is looked at between requests.
LOOK_S = 5
# What the process ends with once this build may start: try again (EX_TEMPFAIL).
READY = 75


def why(state):
    """The refusal's sentence for `state` now, or "" when this build may
    start on it. A /config the gate itself cannot look at is a reason too."""
    try:
        return stateversion.wont_start(state)
    except Exception as e:                                          # noqa: BLE001 (whatever keeps the gate from reading it)
        return f"{product.NAME} will not start: {state} could not be read ({type(e).__name__}: {e})."


def container():
    """The container's name as `docker exec` takes it: the one a host hands
    in, else the hostname."""
    return os.environ.get("HOST_CONTAINERNAME") or os.environ.get("HOSTNAME") or "CONTAINER"


def ways(state):
    """The ways out, as (words, command or "") pairs: the copy to put back
    where there is one this build reads, and the image to go back to."""
    out = []
    try:
        copy = stateversion.copy_for(state) if stateversion.refusal(state) else None
    except Exception:                                               # noqa: BLE001 (no copy named is no way offered)
        copy = None
    if copy is not None:
        out.append((f"To run this image, put back {copy.name}, the copy of the configuration kept from before the "
                    "update. Nothing is deleted: what the configuration holds now is moved into its backups folder, "
                    "and the install key stays where it is. This page gives way to the dashboard once it is done.",
                    f"docker exec {container()} python3 {os.path.join(HERE, 'stateversion.py')} back"))
    out.append((("Otherwise do" if out else "Do") + " what the sentence above says: a release it names is started by "
                "setting the container's image to that release and starting it again.", ""))
    return out


def page(state):
    """The page whole, as bytes: the sentence, the ways out, nothing else."""
    said = why(state) or (f"{product.NAME} can start on this configuration now. The container restarts by itself where it "
                          "has a restart policy; start it again where it has stopped.")
    name = html.escape(product.NAME)
    steps = "".join(f"<li><p>{html.escape(words)}</p>{f'<pre>{html.escape(cmd)}</pre>' if cmd else ''}</li>"
                    for words, cmd in ways(state))
    return (
        "<!doctype html>\n"
        f'<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{name} did not start</title>"
        "<style>body{font:16px/1.5 system-ui,sans-serif;max-width:44rem;margin:2rem auto;padding:0 1rem;"
        "color:#1c1c1c;background:#fafafa}pre{white-space:pre-wrap;word-break:break-word;background:#eee;"
        "padding:.75rem;border-radius:.375rem}@media(prefers-color-scheme:dark){body{color:#e6e6e6;background:#161616}"
        "pre{background:#262626}}</style></head><body>"
        f"<h1>{name} did not start</h1>"
        f"<pre>{html.escape(said)}</pre>"
        "<h2>The way back</h2>"
        f"<ol>{steps}</ol>"
        "<p>The install guide says the same under Upgrading, Rolling back. The container's log carries this "
        "sentence too.</p>"
        "</body></html>\n").encode("utf-8")


class Handler(http.server.BaseHTTPRequestHandler):
    """Every path and every method: the page, and 503."""
    state = "/config"
    server_version = "holding"
    sys_version = ""

    def _answer(self, body=True):
        data = page(self.state)
        self.send_response(503)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Retry-After", "30")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        if body:
            self.wfile.write(data)

    def do_GET(self):       # noqa: N802 (the handler's names)
        self._answer()

    def do_HEAD(self):      # noqa: N802
        self._answer(body=False)

    do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_GET   # noqa: N815

    def log_message(self, *a):
        pass


def serve(state, port, host=""):
    """The server on `port`, answering on a thread: the server itself."""
    handler = type("Holding", (Handler,), {"state": str(state)})
    srv = http.server.ThreadingHTTPServer((host, int(port)), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, name="holding", daemon=True).start()
    return srv


def main(argv):
    state = argv[0] if argv else os.environ.get("DASHBOARD_STATE", "/config")
    try:
        port = int(os.environ.get("DASHBOARD_PORT") or 7680)
    except ValueError:
        port = 7680
    try:
        srv = serve(state, port)
    except OSError as e:
        print(f"holding: port {port} could not be taken ({e}): the reason this build does not start is in this log alone",
              file=sys.stderr, flush=True)
        return 78
    print(f"holding: the reason this build does not start is served on port {port} until {state} is one it starts on",
          flush=True)
    try:
        while why(state):
            time.sleep(LOOK_S)
    except KeyboardInterrupt:
        return 0
    finally:
        srv.shutdown()
        srv.server_close()
    print(f"holding: {state} is one this build starts on now: ending, for the container to start again", flush=True)
    return READY


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
