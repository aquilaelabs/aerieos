"""State 48 to 49: the VS Code extension is no longer an app this
controller offers.

Its switch on the Settings page (apps_vscode) is taken out of
settings.json, where a person who set it has it, since no setting of that
name is read any more. Its downloaded files under /config/apps are left to
the app check, which keeps only what it offers.

Idempotent: a second run finds no such key. Never edited once shipped
(stateversion.py).
"""
import json
from pathlib import Path

# The settings of the apps that left, at state 49.
GONE = ("apps_vscode",)


def run(ctx):
    path = Path(ctx["state"]) / "settings.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(doc, dict) or not any(k in doc for k in GONE):
        return
    for k in GONE:
        doc.pop(k, None)
    tmp = path.with_name(path.name + ".new")
    tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    tmp.replace(path)
