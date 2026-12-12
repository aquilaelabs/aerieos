"""A sealed value kept as text, written one way.

Every store that keeps a secret in a JSON field or a line of a file kept
it as a prefix and the seal in base64, each with its own copy of the three
lines that wrap and unwrap one, and two spellings of the prefix between
them. This is the one wrapper:

    sealed:1:KEYID:BASE64

`1` is the wrapper's own version, KEYID names the key the value was sealed
under (the install key's fingerprint, eight hex characters; empty where
nothing said), and BASE64 is the seal (signing.py's, which carries its own
mark). The key's name opens nothing: it is there so a change of key, and
the Keys page, can tell what is still under the key before without trying
each. The two spellings from before are read for good and written no more:

    bbseal:BASE64
    sealed:BASE64

Only the text is this module's. What seals and opens is handed to each
store as before; a store wraps what `seal` gave it and unwraps before it
calls `unseal`. Standard library only.
"""
import base64
import re

PREFIX = "sealed:"
VERSION = "1"
BEFORE = ("bbseal:", "sealed:")
# () -> the name of the key that seals now, set by the server (the install
# key's fingerprint without its space), or None before it is.
key_id = None
_KEY = re.compile(r"[0-9a-f]{0,16}")


def is_sealed(v):
    """Whether `v` is a sealed value's text, in any spelling."""
    return isinstance(v, str) and v.startswith(BEFORE)


def _parts(v):
    """(wrapper version, key id, base64) of a sealed text, or None."""
    v = str(v or "").strip()
    if v.startswith(PREFIX):
        rest = v[len(PREFIX):]
        bits = rest.split(":")
        if len(bits) == 3 and bits[0] == VERSION and _KEY.fullmatch(bits[1]):
            return VERSION, bits[1], bits[2]
        return ("", "", rest) if len(bits) == 1 else None
    if v.startswith(BEFORE[0]):
        return "", "", v[len(BEFORE[0]):]
    return None


def wrap(blob, key=None):
    """A seal as text, in today's wrapper: `key` names the key it is under
    where that is not the install key (an account's own), "" for none said."""
    kid = key if key is not None else ((key_id() if key_id else "") or "")
    return f"{PREFIX}{VERSION}:{kid if _KEY.fullmatch(str(kid)) else ''}:{base64.b64encode(bytes(blob)).decode()}"


def unwrap(v):
    """The seal a sealed text holds, or None: not a sealed text, or not base64."""
    p = _parts(v)
    if p is None:
        return None
    try:
        return base64.b64decode(p[2], validate=True)
    except ValueError:
        return None


def key_of(v):
    """The name of the key a sealed text says it is under, or "": one
    written before the wrapper said says none."""
    p = _parts(v)
    return p[1] if p else ""


def current(v):
    """Whether a sealed text is in today's wrapper, under the key that seals
    now: what a pass of a key's change need not write again."""
    p = _parts(v)
    return bool(p and p[0] == VERSION and p[1] == ((key_id() if key_id else "") or ""))
