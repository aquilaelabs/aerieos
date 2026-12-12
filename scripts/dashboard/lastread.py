"""What an account was last answered by a slow read, for a page that has read nothing yet.

Some reads cost seconds whoever asks and however often: git over a space's
tree on a share, a node's daemon asked through its agent. A page opened on
one in a new tab sat on placeholders for that long. The handler of such a
read leaves its answer here (keep), and the page asks for that (take, at
GET /api/last) beside the read itself, drawing whichever lands first: the
last answer says when it was read, and the read's own answer always follows
it, so nothing here ever stands in for a read. A page that has read before
in its tab holds its own last answer (page-state.js getLast) and asks
nothing of this.

Kept for the account that was answered and no other, by the address it
asked. A session is nobody here (users.uid_of answers "" for one). An answer
that says an error is never kept, and nothing kept is handed out once who
may see what has changed since (the stamp its caller gives: the accounts',
roles' and spaces' owners' stores), since an answer from before is one the
account might no longer be given.

Its store is /config/lastread.json, so the first page after a restart is
handed one too. Losing it costs one slow read a page.
"""
import json
import threading
import time
from pathlib import Path

# One answer's size in characters, how many are kept in all (the oldest go
# first), and how long between two writes of the store: an answer lost to a
# restart inside that time is one slow read.
MAX_ONE = 300_000
MAX_ALL = 300
WRITE_EVERY = 20

FILE = None
write_json = None
_stamp = None
_lock = threading.Lock()
_kept = None
_wrote = [0.0]
_dirty = [False]


def configure(*, state, write_json_fn, stamp):
    """`stamp()` answers a short text that moves when who may see what moves."""
    globals().update(FILE=Path(state) / "lastread.json", write_json=write_json_fn, _stamp=stamp, _kept=None)
    _wrote[0], _dirty[0] = 0.0, False


def _load():
    """The answers, read from the store once. Called with the lock held."""
    global _kept
    if _kept is None:
        got = {}
        try:
            got = json.loads(FILE.read_text()) if FILE is not None and FILE.is_file() else {}
        except (OSError, ValueError):
            got = {}
        _kept = ({k: v for k, v in got.items() if isinstance(v, dict) and isinstance(v.get("j"), dict)}
                 if isinstance(got, dict) else {})
    return _kept


def _key(uid, path):
    return f"{uid}\n{path}"


def keep(uid, path, answer):
    """Leave `answer` as what `uid` was last answered at `path`; the answer itself, for the handler to send."""
    if not uid or not isinstance(answer, dict) or answer.get("error") or FILE is None:
        return answer
    try:
        if len(json.dumps(answer)) > MAX_ONE:
            return answer
    except (TypeError, ValueError):
        return answer
    now = time.time()
    write = None
    with _lock:
        kept = _load()
        kept[_key(uid, str(path)[:600])] = {"at": int(now * 1000), "stamp": _stamp() if _stamp else "", "j": answer}
        while len(kept) > MAX_ALL:
            del kept[min(kept, key=lambda k: kept[k].get("at") or 0)]
        _dirty[0] = True
        if write_json is not None and now - _wrote[0] >= WRITE_EVERY:
            _wrote[0], _dirty[0] = now, False
            write = dict(kept)
    if write is not None:
        try:
            write_json(FILE, write)
        except OSError:
            pass
    return answer


def take(uid, path):
    """({"at": ms, "j": answer}, 200) of what `uid` was last answered at `path`, or ({}, 200) with nothing kept."""
    if not uid or not path or FILE is None:
        return {}, 200
    with _lock:
        hit = _load().get(_key(uid, str(path)[:600]))
        if hit is not None and hit.get("stamp") != (_stamp() if _stamp else ""):
            del _load()[_key(uid, str(path)[:600])]
            hit = None
    return ({"at": hit.get("at") or 0, "j": hit["j"]} if hit else {}), 200

