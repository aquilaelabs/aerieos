#!/bin/sh
# Copilot CLI for AerieOS, laid out from what the manifest declares for this
# machine (install.fetch in bbtool.json). AerieOS fetched the archive from
# its maker's own releases and held it to the sha256 the manifest carries
# before this ran, so nothing here downloads anything: the step runs with no
# network. A newer release is a moved pin in the manifest, vetted and signed
# in the catalog like any other, and never a change to this file.
set -eu

dir="$(cd "$(dirname "$0")" && pwd)"
archive="$dir/dl/copilot.tar.gz"
[ -f "$archive" ] || { echo "the archive this pack declares for this machine is not at $archive" >&2; exit 1; }
mkdir -p "$dir/bin"
tar -xzf "$archive" -C "$dir/bin" copilot
chmod 0755 "$dir/bin/copilot"
rm -f "$archive"
echo "Copilot CLI is at $dir/bin/copilot"
