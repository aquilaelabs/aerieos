#!/usr/bin/env python3
"""A backup, a move bundle and a sealed value as this tree's own code writes
them, kept as fixtures every later build must still open.

    tools/kept-bundles.py [--version V] [--tree DIR]

A backup is somebody's only copy, a sealed value is a credential nobody
typed twice, and both outlive the build that wrote them by years. So each
release keeps one of each, written by its own code, under
scripts/dashboard/unit/keptbundles/<V>/ (V from VERSION): backup.bbbackup,
move.bundle, sealed.bin, and said.json with what opens them (a password, a
token and a key that are this file's, for a state that is nobody's) and
what must be inside. unit/test_kept_bundles.py opens every one of them with
the tree's code. A release's folder is never written again: aerie lint
holds it to the release's tag. --tree DIR writes them with the code of
another checkout (a release's, from git archive), for a release that was
made before this tool was.
"""
import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DASH = ROOT / "scripts" / "dashboard"
OUT = DASH / "unit" / "keptbundles"

PASSWORD = "a kept backup's own password"
TOKEN = "kept-bundle-token-0123456789abcdefghijklmno"            # 43 of a move token's characters
KEY = hashlib.sha256(b"the kept bundles' own install key").hexdigest().encode()
PLAIN = "a credential sealed at rest, as this release sealed it"
FILES = {"users.json": '{"users": {"ann": {"role": "admin"}}}\n', "settings.json": '{"apps_vscode": false}\n',
         "roadmap.json": '{"projects": {"alpha": [{"id": 1, "text": "the first plan"}]}}\n'}


def make(out, version):
    import backup
    import move
    import signing
    import stateversion
    tmp = Path(tempfile.mkdtemp(prefix="kept-bundles."))
    try:
        state = tmp / "config"
        state.mkdir()
        for name, text in FILES.items():
            (state / name).write_text(text)
        move.configure(state=state, workspace=tmp / "ws", secrets_dir="", write_json_fn=lambda p, o, **k: Path(p).write_text(json.dumps(o)),
                       seal_fn=signing.seal, open_fn=signing.open_with, state_version_fn=stateversion.current,
                       build_version_fn=lambda: version, install_key_fn=lambda: b"", store_paths_fn=lambda: {},
                       page_url_fn=lambda: "", node_ids_fn=lambda: [], bare_metal_fn=lambda: True)
        salt = hashlib.sha256(b"the kept backup's salt").digest()[:16]
        import base64
        # A release from before a copy's manifest said how its key is made says nothing of it.
        kdf = {"kdf": dict(backup.KDF)} if hasattr(backup, "KDF") else {}

        def details(kind, **more):
            return lambda counts: {"kind": kind, "version": version, "state_version": stateversion.current(), "made_at": 0,
                                   "host": "kept", "counts": counts, **more}
        out.mkdir(parents=True)
        move.write_bundle(out / "backup.bbbackup", move.BACKUP_HEADER,
                          details("backup", salt=base64.b64encode(salt).decode(), **kdf), backup.key_from(PASSWORD, salt))
        move.write_bundle(out / "move.bundle", move.HEADER, details("move", token_hash=move.token_hash(TOKEN)), move.key_of(TOKEN))
        (out / "sealed.bin").write_bytes(signing.seal(PLAIN.encode(), KEY))
        said = {"version": version, "format": move.FORMAT, "seal": signing.MAGIC.decode().strip(), "password": PASSWORD, "token": TOKEN,
                "key": KEY.decode(), "plain": PLAIN,
                "files": {name: hashlib.sha256(text.encode()).hexdigest() for name, text in sorted(FILES.items())}}
        (out / "said.json").write_text(json.dumps(said, indent=1, sort_keys=True) + "\n")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return said


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", default=(ROOT / "VERSION").read_text().strip())
    ap.add_argument("--tree", help="the checkout whose code writes them (this one's where none is named)")
    a = ap.parse_args()
    sys.path.insert(0, str(Path(a.tree) / "scripts" / "dashboard" if a.tree else DASH))
    out = OUT / a.version
    if out.exists():
        raise SystemExit(f"{out.relative_to(ROOT)} exists: a version's kept bundles are written once")
    said = make(out, a.version)
    print(f"wrote {out.relative_to(ROOT)}: a backup and a move bundle of format {said['format']}, and a value sealed as {said['seal']}")


if __name__ == "__main__":
    main()
