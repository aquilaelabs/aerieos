"""What a bb verb waits on, written once: a person's Allow, or a job's end.

Six verbs put a request in front of a person and wait for the answer (aerie
phone run, aerie root run, aerie container add, aerie devapp rebuild, new, env set,
remove, start, stop, restart), and each carried the same fifteen-minute poll
of /api/phone with its own copy of the three ways it ends. Two more (aerie run,
aerie emu on a node) queue a job and stream its log until it stops, with the same
loop twice. This is those loops, each kept once; the sentence a refusal is
said with stays with the verb, because "the operator said no" and "the
rebuild was not allowed" are different verbs' words.

Polled rather than pushed: a shell command waiting on a person, and a person
is slow in a way no callback improves.

`auth` is the header to ask with, or "" for the one the verb itself was
handed, which bbapi sends when it is given none (AERIE_AUTH_HEADER).
"""
import sys
import time

import bbapi
from say import SAY, EXIT_DENIED, EXIT_UNANSWERED, ended, need


# How long what a person approved may run before the verb stops waiting on
# it, in seconds: a root command's ten minutes, its way to the node and
# back, and a margin (phone.decide, nodes.root_wait).
RUN_SECONDS = 720


def outcome(auth, rid, denied, unanswered="nothing was done, and the ask is over: ask again when a person is there to answer"):
    """What became of ask #rid, once a second for up to fifteen minutes: the
    outcome once it is done. A refusal from the API ends the verb with its
    sentence, a No with `denied` (the verb's own words), and silence with the
    quarter hour's and what became of it, which is nothing: an ask nobody
    answered is over on the controller too and leaves the bell. Each of the
    two ends with an exit code of its own (say.EXIT_DENIED,
    EXIT_UNANSWERED).

    An ask a person approved is answered, however late in the quarter hour:
    from then the wait is for what it started (RUN_SECONDS), and one that
    has not ended by then is said as that, never as nobody answering."""
    # A read that nothing answered (a timeout, a restart) is asked again, a
    # minute's worth in a row, before the verb gives up saying the ask was
    # made and its number (one slow read ended it with a bare 'The
    # read operation timed out').
    missed = waited = ran = 0
    while ran < RUN_SECONDS if ran else waited < 900:
        time.sleep(1)
        waited += 1
        if ran:
            ran += 1
        st, o = bbapi.request("/api/phone", {"action": "outcome", "id": rid}, auth=auth)
        if st is None:
            missed += 1
            if missed >= 60:
                sys.exit(f"{SAY} ERROR: ask #{rid} was made, and the controller stopped answering while it waited "
                         f"({o.get('error') or 'no answer'}): the bell says whether it is still waiting")
            continue
        missed = 0
        need(o)
        if o["state"] == "denied":
            ended(f"{SAY} {denied}", EXIT_DENIED)
        if o["state"] == "done":
            return o
        if o["state"] == "expired":
            break
        if o["state"] == "running" and not ran:
            ran = 1
    if ran:
        sys.exit(f"{SAY} ERROR: ask #{rid} was approved, and what it started has not ended after "
                 f"{RUN_SECONDS // 60} minutes: a person reads what became of it on the Jobs page")
    ended(f"{SAY} nobody answered within fifteen minutes: {unanswered}", EXIT_UNANSWERED)


def follow(auth, jid):
    """Job jid's log streamed to stdout as it grows, once a second until the
    job stops: the row as it ended, and its state (succeeded, failed or
    canceled). A refusal from the API ends the verb with its sentence."""
    shown = 0
    while True:
        j = bbapi.call(f"/api/v1/jobs?id={jid}", auth=auth)
        need(j)
        log = j.get("log") or ""
        if len(log) > shown:
            sys.stdout.write(log[shown:])
            sys.stdout.flush()
            shown = len(log)
        if j["state"] in ("succeeded", "failed", "canceled"):
            return j, j["state"]
        time.sleep(1)
