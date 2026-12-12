"""Behind `aerie router-key`: the model router's address, this project's
own key and the models it offers, for an Any model session at its start
(bb-tty's launcher writes OpenCode's config from it). Prints the JSON the
controller answers, {} where no router allows the project.

AERIE_PROJECT is the project. The auth header is bbapi's own (AERIE_AUTH_HEADER,
from aerie).
"""
import json
import os
import sys
import urllib.parse

import bbapi
from say import SAY

proj = os.environ.get("AERIE_PROJECT", "")
if not proj:
    sys.exit(f"{SAY} ERROR: no space: run it inside one, or set AERIE_PROJECT")
d = bbapi.call("/api/router-key?project=" + urllib.parse.quote(proj), timeout=20)
print(json.dumps(d))
