#!/bin/sh
# Codex CLI for AerieOS, laid out from what the manifest declares for this
# machine (install.fetch in bbtool.json). AerieOS fetched the archive from
# its maker's own releases and held it to the sha256 the manifest carries
# before this ran, so nothing here downloads anything: the step runs with no
# network. A newer release is a moved pin in the manifest, vetted and signed
# in the catalog like any other, and never a change to this file.
set -eu

dir="$(cd "$(dirname "$0")" && pwd)"
# The release's own package: its three programs under bin, and beside them
# what they run (its sandbox helper, its search tool), found from where the
# programs are.
archive="$dir/dl/codex.tar.gz"
[ -f "$archive" ] || { echo "the archive this pack declares for this machine is not at $archive" >&2; exit 1; }
tar -xzf "$archive" -C "$dir" bin codex-path codex-resources codex-package.json
chmod 0755 "$dir/bin/codex" "$dir/bin/codex-code-mode-host" "$dir/bin/codex-exec-server"
rm -f "$archive"
echo "Codex CLI is at $dir/bin/codex"
