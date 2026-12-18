#!/bin/sh
# OpenCode for AerieOS, laid out from what the manifest declares for this
# machine (install.fetch in bbtool.json). AerieOS fetched each archive from
# its maker's own releases and held it to the sha256 the manifest carries
# before this ran, so nothing here downloads anything: the step runs with no
# network. A newer release is a moved pin in the manifest, vetted and signed
# in the catalog like any other, and never a change to this file.
set -eu

dir="$(cd "$(dirname "$0")" && pwd)"
# The build for this machine: a musl system (Alpine) has its own archives,
# here only on such a machine, and a processor with no AVX2 takes the
# baseline build, declared beside the other.
kind=""
if [ -f "$dir/dl/opencode-musl.tar.gz" ]; then kind="-musl"; fi
archive="$dir/dl/opencode$kind.tar.gz"
if [ -f "$dir/dl/opencode-baseline$kind.tar.gz" ] && ! grep -qw avx2 /proc/cpuinfo 2>/dev/null; then
    archive="$dir/dl/opencode-baseline$kind.tar.gz"
fi
[ -f "$archive" ] || { echo "the archive this pack declares for this machine is not at $archive" >&2; exit 1; }
mkdir -p "$dir/bin"
tar -xzf "$archive" -C "$dir/bin" opencode
chmod 0755 "$dir/bin/opencode"
rm -f "$dir/dl/opencode.tar.gz" "$dir/dl/opencode-baseline.tar.gz" "$dir/dl/opencode-musl.tar.gz" "$dir/dl/opencode-baseline-musl.tar.gz"
echo "OpenCode is at $dir/bin/opencode"
