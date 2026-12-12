"""The coding agents' rows as a node is handed them, for a test that runs a
node's own readers (bb-agent-hook, bb-tty, login-list.py): the file a
bundle carries as config/agents.json, written here with the agents this
release carries and the ones the test's own packs bring, by the one function
the controller writes it with (agents.rows_json)."""
import os
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import agents  # noqa: E402
import toolpacks  # noqa: E402


def write(path, *recs):
    """Write the rows file at `path` for these pack records (each as
    toolpacks keeps one: name, manifest, tier), beside the release's own.
    The path, for AERIE_AGENTS_JSON."""
    got = tuple((r["name"], (r["manifest"].get("label") or r["name"]), r["manifest"]["pack_agent"])
                for r in recs if (r.get("manifest") or {}).get("pack_agent"))
    with mock.patch.object(agents, "pack_source", lambda: got), mock.patch.dict(os.environ, {"AERIE_AGENTS_JSON": ""}):
        agents._packs.update(key=None, rows=())
        text = agents.rows_json()
    agents._packs.update(key=None, rows=())
    Path(path).write_text(text, encoding="utf-8")
    return str(path)


def of(manifest, name=None, tier="vetted"):
    """A pack record for a manifest as a test writes one, checked."""
    m, errors = toolpacks.validate(manifest)
    assert not errors, errors
    return {"name": name or m["name"], "url": f"https://example.com/{m['name']}", "commit": "a" * 40, "manifest": m, "tier": tier}


def write_adapters(path, adapters):
    """The same from {name: a cleaned adapter} (a manifest's `agent` as
    toolpacks.validate keeps it), for a test that holds no record."""
    return write(path, *({"name": n, "manifest": {"label": n, "pack_agent": a}} for n, a in adapters.items()))


def bundle(d, *recs):
    """A node's root bundle for a test, as far as the coding agents go:
    DIR/current/config/agents.json with the release's agents and the
    recs' (write, above), and DIR/current/scripts/dashboard/agent-words.json
    as the tree has it. The folder, for a node agent's ROOT_BUNDLE_DIR."""
    cur = Path(d) / "current"
    (cur / "config").mkdir(parents=True, exist_ok=True)
    (cur / "scripts" / "dashboard").mkdir(parents=True, exist_ok=True)
    write(cur / "config" / "agents.json", *recs)
    words = Path(__file__).resolve().parents[1] / "agent-words.json"
    (cur / "scripts" / "dashboard" / "agent-words.json").write_text(words.read_text(encoding="utf-8"), encoding="utf-8")
    return str(d)


def bundle_adapters(d, adapters):
    """The same from {name: a cleaned adapter}."""
    return bundle(d, *({"name": n, "manifest": {"label": n, "pack_agent": a}} for n, a in adapters.items()))


def handed(test, node, *recs):
    """Hand a node agent this release's rows for one test: `node` is its
    base module or a loaded agent (agentpkg), whose ROOT_BUNDLE_DIR is a
    bundle made here (bundle, above) until the test ends. The folder."""
    import shutil
    import tempfile
    d = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, d, True)
    was = node.ROOT_BUNDLE_DIR
    test.addCleanup(lambda: setattr(node, "ROOT_BUNDLE_DIR", was))
    node.ROOT_BUNDLE_DIR = bundle(d, *recs)
    return d
