"""State 44 to 45: a sealed value is kept as text one way, and four things
kept open are sealed.

A store's sealed field was a prefix and the seal in base64, in two
spellings (bbseal: and sealed:), with no room to say which key it is under.
From here each is written sealed:1:KEYID:BASE64 (sealtext.py), which a
build from before this state reads as a plain value: so the state moves,
and such a build refuses this /config in one sentence where it would have
taken a seal's text for the secret itself.

With it, what was still kept open is sealed under the install key: the
private keys of the certificates served through a node's nginx and the
ACME account's (nginxproxy.py), every account's share password, an NT hash
that stands for the password on every share (users.py), and what the
containers another system ran were set with, their environments among it
(adoptapps.py).

Sealing needs the install key, which a migration is not handed, so this
one asks for it as 0043 did: the file `seal-again` in the state, which the
start reads once the migrations have run (installkey.settle) and answers
with one round of every pass under today's key. Each pass seals what it
finds open, writes what it opens in today's wrapper, and leaves what it
cannot open as it is. An install with no install key keeps everything as
it was.

Idempotent: asked twice, the round runs twice and seals the same things.
Never edited once shipped (stateversion.py).
"""
from pathlib import Path


def run(ctx):
    (Path(ctx["state"]) / "seal-again").write_text("written by migration 0045: every seal once more, in the one wrapper\n")
