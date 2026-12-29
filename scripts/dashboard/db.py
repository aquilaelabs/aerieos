#!/usr/bin/env python3
"""The controller's store: the one SQLite connection, the numbered migrations
that shape it, the ids minted for its rows and the audit trail every mutation
writes. Nothing here is about nodes; the node registry, the jobs, artifacts
and tokens are tables other modules read and write through _exec() and
_rows(), and nodes.py was merely the first of them.

The one-way doors this module owns were paid when the store first landed
(docs/nodes.md §15):

  * ids are minted, never addresses, never reused (door 1);
  * every mutation is attributed and audited from the first day there is a
    table to write it in (door 2);
  * the schema moves only by numbered migrations from 0001: JSON is TEXT,
    ids and times are app-side (door 6);
  * nothing in the schema assumes one operator: pools, token kinds and
    principals are data, not booleans (door 8).

Storage is /config's database file, SQLite: today's name ({slug}.db, the
table's slug) on a new install, the name it had where an install made it
before (product.found). The notebook's JSON files are NOT this module's business: they
are small, human-edited and read whole, and they stay where they are.
"""

import sys
import contextlib
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path

sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))  # the product's names
import product

HERE = Path(__file__).resolve().parent
MIGRATIONS = HERE / "migrations"


STATE = None
_db = None
# One connection, one lock. sqlite3 serializes on its own, but a lock makes
# read-modify-write sequences whole.
_lock = threading.RLock()


def configure(*, state):
    """Open the store and bring its schema up to date: the boot's half."""
    globals()["STATE"] = Path(state)
    globals()["_audit_key"] = None
    _open()
    migrate()


def open_readonly(state):
    """Open the store to read it: no migration and no writes.

    For `aerie nodes` and anything else that looks without being the boot: a
    read-only caller mutating the store on its way in would make "look at
    the list" a write, and two processes racing the boot's.

    A store that is not there yet is not made by a look: opening one makes
    its file, and a boot hook's look at a new machine's /config, landing
    before the controller's first start read that folder, left a database
    there for the state gate to take as an old build's, so the controller
    never started on that machine. Raises FileNotFoundError instead.
    """
    if not product.found(Path(state), DB_NAME).is_file():
        raise FileNotFoundError(f"{product.found(Path(state), DB_NAME)} is not there yet: the controller makes it at its first start")
    globals()["STATE"] = Path(state)
    globals()["_audit_key"] = None
    _open()


# ---------------------------------------------------------------------------
# the engine

# The database file's name, with the slug it is made under (product.found).
DB_NAME = "{slug}.db"

def _open():
    global _db
    dbfile = product.found(STATE, DB_NAME)
    dbfile.parent.mkdir(parents=True, exist_ok=True)
    _db = sqlite3.connect(dbfile, check_same_thread=False)
    _db.row_factory = sqlite3.Row
    # WAL so the poll's reads never block a write; NORMAL is durable enough
    # for state that can be re-derived, and it is what keeps the fsync cost
    # off the request path.
    _db.execute("PRAGMA journal_mode=WAL")
    _db.execute("PRAGMA synchronous=NORMAL")


def _exec(sql, args=()):
    with _lock:
        cur = _db.execute(sql, args)
        if not (_held and _held_by == threading.get_ident()):
            _db.commit()
        return cur


# How deep a thread is in transaction(), and which thread: moved under
# _lock alone. Nothing that waits on the store's condition belongs inside
# one, since the wait lets go of the lock with the transaction still open.
_held = 0
_held_by = 0


@contextlib.contextmanager
def transaction():
    """What is read and what is then written, as one: the store's lock held
    from the first statement to the last and one commit when the outermost
    leaves, so no other thread's statement lands between a row read and the
    write decided by it, and a stop half-way leaves none of it.
    Whatever raises out of the outermost takes all of it back. One
    inside another is the same transaction."""
    global _held, _held_by
    with _lock:
        _held += 1
        _held_by = threading.get_ident()
        try:
            yield
        except BaseException:
            _held -= 1
            if not _held:
                _db.rollback()
            raise
        _held -= 1
        if not _held:
            _db.commit()


def _rows(sql, args=()):
    with _lock:
        return [dict(r) for r in _db.execute(sql, args).fetchall()]


# ---------------------------------------------------------------------------
# migrations

def script(text, version=None, name=""):
    """A numbered migration's SQL (statemigrations/NNNN_*.sql, run by
    stateversion in the one sequence): its statements in one
    transaction, all or none. With its number it is recorded in
    schema_migrations in that same transaction, as the first ten are, so
    the database says by itself which schema it holds, whatever became of
    the stamp beside it."""
    with _lock, _whole():
        for stmt in _statements(text):
            _db.execute(stmt)
        if version is not None:
            _db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied INTEGER NOT NULL)")
            _db.execute("INSERT OR REPLACE INTO schema_migrations (version, name, applied) VALUES (?, ?, ?)",
                        (int(version), str(name), int(time.time())))


def applied():
    """The numbers of the schema files this database says it has had."""
    with _lock:
        try:
            return {r[0] for r in _db.execute("SELECT version FROM schema_migrations").fetchall()}
        except sqlite3.Error:
            return set()


@contextlib.contextmanager
def _whole():
    """One migration as one transaction, its CREATE and ALTER statements
    with its rows. The connection opens a transaction by itself only before
    a statement that changes rows, so one that changes the schema would
    otherwise be committed as it ran and stay behind a later statement's
    failure, for the next start to stop on as a table that already exists.
    Begun here by name, SQLite holds the schema's changes in the transaction
    too: whatever raises takes all of it back, and a process killed inside
    one leaves nothing of it in the file."""
    if _db.in_transaction:
        _db.commit()
    _db.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        _db.rollback()
        raise
    _db.commit()


def migrate():
    """Apply every migrations/NNNN_*.sql not yet applied, in order: the
    schema every supported install has (0001 to 0010, which 0.9.0's first
    releases carry), for a database made new. migrations/ takes no new file
    (aerie lint): a later change to the schema is a numbered migration in
    statemigrations/, run with /config's in one sequence.

    Numbered files, run inside one transaction each, recorded in a table of
    their own: the same shape at both tiers, and the discipline door 6 hangs
    on. A migration that half-applied would leave the version unrecorded and
    the transaction rolled back, so boot either has a version or an error,
    never something in between.
    """
    with _lock:
        _db.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY, name TEXT NOT NULL,
            applied INTEGER NOT NULL)""")
        done = {r[0] for r in _db.execute(
            "SELECT version FROM schema_migrations").fetchall()}
        for f in sorted(MIGRATIONS.glob("[0-9][0-9][0-9][0-9]_*.sql")):
            version = int(f.name[:4])
            if version in done:
                continue
            text = f.read_text(encoding="utf-8")
            with _whole():
                for stmt in _statements(text):
                    _db.execute(stmt)
                _db.execute(
                    "INSERT INTO schema_migrations (version, name, applied) "
                    "VALUES (?, ?, ?)", (version, f.name, int(time.time())))


def checkpoint():
    """The write-ahead log folded into the database, so a copy of the file
    alone is whole (a move's bundle)."""
    fold()


# How often the log is folded on its own. A minute: what a hard kill
# can lose at most, and a fold of a minute's frames is milliseconds.
FOLD_S = 60


def fold():
    """The write-ahead log folded into the database file and cut back to
    nothing, so the file alone is the state: every minute and on a clean
    stop. SQLite folds on its own only at a thousand pages, and on
    a mount where the index it keeps beside the log is not trusted across
    a restart (a /mnt/user path, FUSE: a container re-created there came
    back with the state of the last fold, 25 minutes before, and both
    nodes' rotated tokens unknown) that is 25 minutes gone. A reader
    half-way through leaves the fold to the next minute: (busy, frames,
    folded) as SQLite says it, or (0, 0, 0) with no store open."""
    if _db is None:
        return (0, 0, 0)
    with _lock:
        if _held and _held_by == threading.get_ident():
            # Inside this thread's own transaction the log cannot be folded
            # (SQLite refuses with the table locked), and what it holds is
            # not committed yet: the next fold takes it.
            return (1, 0, 0)
        row = _db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    return tuple(row) if row else (0, 0, 0)


def through():
    """What was just committed, in the database file before anybody is told
    of it: a token handed to a node, at its enrollment and at
    each rotation. The store commits to its log and syncs that at a fold
    (the synchronous setting is NORMAL: FULL would sync on every heartbeat,
    which on a FUSE /config is the page waiting on the disk all day), so the
    last minute's commits are what a power cut can take; the few that must
    not go that way are folded as they are made. A job is not one of them:
    every listing read from a node is a job too, and one lost in its first
    minute is seen to be gone and pressed again, where a token lost is a
    node locked out. Never raises: the minute's fold is still coming."""
    with contextlib.suppress(sqlite3.Error):
        fold()


def start_folding(every=FOLD_S):
    """The minute loop that folds, a daemon thread beside the server's others."""
    def loop():
        while True:
            time.sleep(every)
            try:
                fold()
            except sqlite3.Error as e:                               # the loop outlives one bad pass
                print(f"[dashboard] db: the log was not folded: {e}", flush=True)
    threading.Thread(target=loop, name="fold", daemon=True).start()


def _statements(text):
    """Split a migration into statements on blank-line boundaries, comments
    stripped. That contract is declared in 0001's header, so a migration that
    forgets it reads it at the top of the file it copied."""
    out, cur = [], []
    for line in text.splitlines():
        if line.strip().startswith("--"):
            continue
        if not line.strip():
            if cur:
                out.append("\n".join(cur))
                cur = []
            continue
        cur.append(line)
    if cur:
        out.append("\n".join(cur))
    return [s for s in out if s.strip()]


# ---------------------------------------------------------------------------
# ids

def mint(prefix):
    """n_9f2c41d7: short, prefixed, unguessable enough to never collide in a
    table this size, and never derived from anything (door 1: an id that
    encodes a fact goes stale when the fact does)."""
    return f"{prefix}_{secrets.token_hex(4)}"


def minted(prefix, insert, tries=6):
    """A row put in under a new id: insert(id) runs the INSERT, and is run
    again with another id when the table holds that one already. The id it
    went in under. An id is 32 bits, so in a table of some hundred thousand
    rows about one insert in twenty thousand meets one that is there, and
    that row was lost with a line in the log: an audit row, a job."""
    for left in range(tries - 1, -1, -1):
        rid = mint(prefix)
        try:
            insert(rid)
            return rid
        except sqlite3.IntegrityError as e:
            if not left or "UNIQUE" not in str(e).upper():
                raise
    return None




# ---------------------------------------------------------------------------
# audit

_audit_key = None


def _audit_mac_key():
    """The install's own key for the audit's digests, made once beside the
    database: a plain hash of a body holding one short secret (a backup's
    password) could be guessed offline by anyone reading the audit;
    keyed, the same parameters still read as the same digest here."""
    global _audit_key
    if _audit_key is None:
        f = Path(STATE or ".") / ".audit-key"
        try:
            k = f.read_bytes()
        except OSError:
            k = b""
        if len(k) < 32:
            k = secrets.token_bytes(32)
            try:
                fd = os.open(str(f), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as w:
                    w.write(k)
            except FileExistsError:
                k = f.read_bytes() if len(f.read_bytes()) >= 32 else k
            except OSError:
                pass
        _audit_key = k
    return _audit_key


def audit(principal, action, target, params):
    """One row per mutation: when, who, what, on what, and a digest of the
    parameters (never the parameters themselves, which may carry tokens and
    env text). History that was never written cannot be backfilled (door 2),
    which is why this lands with the schema and not with the first screen
    that displays it."""
    blob = json.dumps(params, sort_keys=True, default=str) if params else ""
    digest = (f"mac:{hmac.new(_audit_mac_key(), blob.encode(), hashlib.sha256).hexdigest()[:12]}"
              f"·{len(blob)}b" if blob else "")
    try:
        minted("a", lambda rid: _exec(
            "INSERT INTO audit (id, at, principal, action, target, params) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (rid, int(time.time()), str(principal), str(action)[:200],
             str(target)[:200], digest)))
    except sqlite3.Error as e:
        # Bookkeeping must never break the mutation it records: a full disk
        # mid-flight costs the row and says so, not the operator's action.
        print(f"[db] audit write failed: {e}", flush=True)


# The audit trail is a record, not a log, so the logs' days do not reach it;
# it is still not kept for ever: a year, and never more than this many rows.
AUDIT_DAYS = 365
AUDIT_MAX_ROWS = 200_000


def prune_audit():
    """Drop audit rows older than AUDIT_DAYS, then the oldest past
    AUDIT_MAX_ROWS. How many went."""
    try:
        before = _rows("SELECT COUNT(*) AS n FROM audit")[0]["n"]
        _exec("DELETE FROM audit WHERE at < ?", (int(time.time()) - AUDIT_DAYS * 86400,))
        _exec("DELETE FROM audit WHERE id IN (SELECT id FROM audit ORDER BY at DESC LIMIT -1 OFFSET ?)",
              (AUDIT_MAX_ROWS,))
        return before - _rows("SELECT COUNT(*) AS n FROM audit")[0]["n"]
    except sqlite3.Error as e:
        print(f"[db] audit sweep skipped: {e}", flush=True)
        return 0


def audit_page(n=100, before=0, principal="", target=""):
    """A page of the audit for the Audit page, newest first:
    the rows before `before` (a unix time, 0 for now), by one principal
    and one target where asked, with how many match in all."""
    where, args = [], []
    if before:
        where.append("at < ?")
        args.append(int(before))
    if principal:
        where.append("principal = ?")
        args.append(str(principal))
    if target:
        where.append("target = ?")
        args.append(str(target))
    w = (" WHERE " + " AND ".join(where)) if where else ""
    rows = _rows(f"SELECT * FROM audit{w} ORDER BY at DESC, id DESC LIMIT ?", (*args, int(n)))
    total = _rows(f"SELECT COUNT(*) AS n FROM audit{w}", tuple(args))
    return rows, int(total[0]["n"]) if total else 0


def audit_tail(n=50):
    """The newest rows, for tests and a future view; not an endpoint yet."""
    return _rows("SELECT * FROM audit ORDER BY at DESC, id DESC LIMIT ?",
                 (int(n),))
