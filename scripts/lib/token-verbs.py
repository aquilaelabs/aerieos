"""Behind `aerie token keep` (cmd_token in bb): the session token in AERIE_TOKEN,
stored where this account's sessions on this machine read it
(bbapi.keep_token), for the agent to run for a session that is idle.

Arguments: the verb, keep. HOME is the account's home on this machine.
"""
import os
import sys
from say import SAY

import bbapi

if sys.argv[1:] != ["keep"]:
    sys.exit("usage: token-verbs.py keep")
# Said and failed when it was not kept: the agent logs what this prints, and
# a keep that wrote nothing used to exit 0, so an idle session's token ran
# out with nothing anywhere saying why.
why = bbapi.keep_token(os.environ["AERIE_TOKEN"])
if why:
    sys.exit(f"{SAY} ERROR: the session token was not kept under {os.environ.get('HOME', '?')}: {why}")
