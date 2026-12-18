#!/bin/sh
# Claude Code for AerieOS, laid out from what the manifest declares for this
# machine (install.fetch in bbtool.json). AerieOS fetched the program from
# its maker's own downloads and held it to the sha256 the manifest carries
# before this ran, so nothing here downloads anything: the step runs with no
# network. A newer release is a moved pin in the manifest, vetted and signed
# in the catalog like any other, and never a change to this file.
set -eu

dir="$(cd "$(dirname "$0")" && pwd)"
[ -f "$dir/dl/claude" ] || { echo "the program this pack declares for this machine is not at $dir/dl/claude" >&2; exit 1; }
mkdir -p "$dir/bin"
mv -f "$dir/dl/claude" "$dir/bin/claude"
chmod 0755 "$dir/bin/claude"
echo "Claude Code is at $dir/bin/claude"
