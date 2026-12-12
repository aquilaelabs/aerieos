#!/usr/bin/env bash
# Builds the appliance image: the Debian tree by mkosi, pinned
# to image/SNAPSHOT, sealed as a read-only squashfs with its dm-verity tree
# (image/seal-root) and laid into a disk with
# two root slots, GRUB for UEFI and BIOS, and a data partition. Root, since
# mkosi installs packages and the disk is assembled on a loop device.
#
#   sudo image/build.sh [--out DIR] [--tree-only] [--from-tree DIR] [--all-disks]
#
# What comes out, under DIR (image/out by default), each with its .sha256:
#   aerieos-os-VERSION.stick.raw.xz   the disk with GRUB loading the slot into memory: the USB edition
#   aerieos-os-VERSION.iso            the installer: boots the same root live, lays a disk out with lay-disk
#   aerieos-os-VERSION.qcow2          the same disk for Proxmox, libvirt and other QEMU hosts, which the boot test runs
#   aerieos-os-VERSION.raw.xz         with --all-disks: the whole disk, for an installed machine or a VM
#   aerieos-os-VERSION.ova            with --all-disks: the same disk for VMware and VirtualBox (a stream-optimized VMDK with its descriptor)
#   aerieos-os-VERSION.root.squashfs  one root slot with its dm-verity tree, what an update writes into the other slot
#   aerieos-os-VERSION.vmlinuz        the slot's kernel and initrd, kept on the ESP beside it
#   aerieos-os-VERSION.initrd         ...the initrd carrying the tree's root hash, so it mounts this root and no other
#   aerieos-os-VERSION.verity         that root hash, which an update holds the slot it wrote to
#   aerieos-os-VERSION.release        the stamp the image carries at /usr/lib/aerieos-os/release
#   aerieos-os-VERSION.packages       every package in it with its version, for the weekly rebuild's diff
# A release carries two of them, the ISO and the stick (build-image.yml's
# appliance-publish); an update takes the slot out of the ISO.
#
# --tree-only stops after mkosi (the tree under DIR/mkosi/tree, for a look);
# --from-tree DIR assembles the disk from a tree built before; --all-disks
# makes the raw.xz and the OVA too, which no release carries and a tag's
# build no longer spends its time on. MKOSI_PACKAGE_CACHE
# names a folder for mkosi's package cache, which the image workflow keeps
# between runs. The disk is image/lay-disk's, its numbers
# image/partitions.sh's, and docs/image.md says why each is so.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TREE_SRC="$(cd "$HERE/.." && pwd)"
# shellcheck source=image/partitions.sh
. "$HERE/partitions.sh"
OUT="$HERE/out"
TREE_ONLY=0
FROM_TREE=""
ALL_DISKS=0
MKOSI_PIN="${MKOSI_PIN:-25.3}"
# The gh an OS update verifies the next image's build attestation with: a
# pinned release checked against its sha256, since Debian's (2.46) predates
# --bundle and asked for a sign-in the machine never has, so every online
# update was refused.
GH_PIN=2.102.0
GH_SHA256=bb766f710eef8ede859c18578c72c327597cd4c8a85b06001b1f3843c6019386

usage() { sed -n '2,32p' "$0" | sed 's/^# \{0,1\}//'; }
die() { echo "build.sh: $*" >&2; exit 1; }
say() { printf '\n== %s\n' "$*"; }
# again COMMAND...: the command until it passes, five times at most with a
# growing wait between, for what is asked of the network near the end of a
# build of an hour: one answer that did not come would end it there.
# BUILD_FETCH_WAIT is the first wait's seconds.
again() {
    local try
    for try in 1 2 3 4 5; do
        "$@" && return 0
        [ "$try" -lt 5 ] || break
        echo "build.sh: $1 failed (try $try of 5): trying again" >&2
        sleep $(( try * ${BUILD_FETCH_WAIT:-10} ))
    done
    return 1
}

while [ $# -gt 0 ]; do
    case "$1" in
        --out) OUT="$(realpath -m "${2:?--out needs a directory}")"; shift 2 ;;
        --tree-only) TREE_ONLY=1; shift ;;
        --from-tree) FROM_TREE="$(realpath "${2:?--from-tree needs a directory}")"; shift 2 ;;
        --all-disks) ALL_DISKS=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 1 ;;
    esac
done

# ---- what this build is -----------------------------------------------------
SNAPSHOT="$(tr -d '[:space:]' < "$HERE/SNAPSHOT")"
case "$SNAPSHOT" in [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]T[0-9][0-9][0-9][0-9][0-9][0-9]Z) ;; *) die "image/SNAPSHOT is not a snapshot.debian.org timestamp (YYYYMMDDTHHMMSSZ): $SNAPSHOT" ;; esac
MIRROR="https://snapshot.debian.org/archive/debian/${SNAPSHOT}/"
version() {
    local target tag ordinal short
    target="$(head -1 "$TREE_SRC/VERSION" 2>/dev/null | tr -d '[:space:]')"
    if tag="$(git -C "$TREE_SRC" describe --tags --exact-match HEAD 2>/dev/null)"; then printf '%s' "${tag#v}"; return; fi
    if [ -d "$TREE_SRC/.git" ] || [ -f "$TREE_SRC/.git" ]; then
        ordinal="$(git -C "$TREE_SRC" rev-list --count HEAD 2>/dev/null || echo 0)"
        short="$(git -C "$TREE_SRC" rev-parse --short=7 HEAD 2>/dev/null || echo unstamped)"
        printf '%s-dev.%s+%s' "${target:-0.0.0}" "$ordinal" "$short"; return
    fi
    printf '%s' "${target:-unstamped}"
}
VERSION="$(version)"
NAME="aerieos-os-${VERSION}"
# One day, not now: every file in the tree and the squashfs is stamped with
# the snapshot's day, so the same inputs make the same image.
SOURCE_DATE_EPOCH="$(date -u -d "${SNAPSHOT:0:8} ${SNAPSHOT:9:2}:${SNAPSHOT:11:2}:${SNAPSHOT:13:2}" +%s)"
export SOURCE_DATE_EPOCH

need() { command -v "$1" >/dev/null 2>&1 || die "$1 is not here: $2"; }
[ "$(id -u)" -eq 0 ] || die "run as root: mkosi installs packages and the disk is assembled on a loop device"
mkdir -p "$OUT"

# ---- the tree, by mkosi -----------------------------------------------------
TREE="$FROM_TREE"
if [ -z "$TREE" ]; then
    need mkosi "pip install 'mkosi @ https://github.com/systemd/mkosi/archive/refs/tags/v${MKOSI_PIN}.tar.gz' (what the image workflow pins; mkosi is not on PyPI)"
    say "mkosi ${MKOSI_PIN}: Debian trixie from ${MIRROR}"
    # The controller's own packages, from the one list the Dockerfile and a
    # bare-metal install read, as a second packages file beside mkosi.conf.
    {
        echo "[Content]"
        echo "Packages="
        bash "$TREE_SRC/scripts/lib/controller-packages.sh" deb core tools host | sed 's/^/        /'
    } > "$OUT/controller-packages.conf"
    rm -rf "$OUT/mkosi"
    mkdir -p "$OUT/mkosi"
    pkgcache=()
    if [ -n "${MKOSI_PACKAGE_CACHE:-}" ]; then
        mkdir -p "$MKOSI_PACKAGE_CACHE"
        pkgcache=(--package-cache-dir "$MKOSI_PACKAGE_CACHE")
    fi
    mkosi --directory "$HERE" --output-directory "$OUT/mkosi" --mirror "$MIRROR" \
          --include "$OUT/controller-packages.conf" "${pkgcache[@]}" \
          --environment "AERIE_OS_VERSION=$VERSION" --environment "AERIE_OS_REV=$(git -C "$TREE_SRC" rev-parse HEAD 2>/dev/null || echo unstamped)" \
          --force build
    TREE="$OUT/mkosi/tree"
fi
[ -d "$TREE/usr/lib/aerieos-os" ] || die "no AerieOS tree at $TREE"
# What the installer on the ISO lays a disk out with: the
# same layout script, numbers and menu this build uses, in the image.
install -m 0755 "$HERE/lay-disk" "$TREE/usr/lib/aerieos-os/lay-disk"
install -m 0644 "$HERE/partitions.sh" "$TREE/usr/lib/aerieos-os/partitions.sh"
install -m 0644 "$HERE/grub.cfg" "$TREE/usr/lib/aerieos-os/grub.cfg"
# gh, pinned (above), and the Sigstore trusted root of the day it was built,
# which an update from a folder verifies its bundle against with no network.
say "gh ${GH_PIN}"
need curl "curl"
again curl -fsSL --connect-timeout 30 -o "$OUT/gh.tar.gz" "https://github.com/cli/cli/releases/download/v${GH_PIN}/gh_${GH_PIN}_linux_amd64.tar.gz" \
    || die "gh ${GH_PIN}'s archive could not be downloaded"
echo "${GH_SHA256}  $OUT/gh.tar.gz" | sha256sum -c - >/dev/null || die "gh ${GH_PIN}'s archive does not match its pinned sha256"
tar -xzf "$OUT/gh.tar.gz" -C "$OUT" "gh_${GH_PIN}_linux_amd64/bin/gh"
install -m 0755 "$OUT/gh_${GH_PIN}_linux_amd64/bin/gh" "$TREE/usr/bin/gh"
rm -rf "${OUT:?}/gh.tar.gz" "${OUT:?}/gh_${GH_PIN}_linux_amd64"
trusted_root() {
    "$TREE/usr/bin/gh" attestation trusted-root > "$TREE/usr/lib/aerieos-os/trusted-root.jsonl.new" \
        && [ -s "$TREE/usr/lib/aerieos-os/trusted-root.jsonl.new" ]
}
if again trusted_root; then
    mv "$TREE/usr/lib/aerieos-os/trusted-root.jsonl.new" "$TREE/usr/lib/aerieos-os/trusted-root.jsonl"
else
    rm -f "$TREE/usr/lib/aerieos-os/trusted-root.jsonl.new"
    die "gh attestation trusted-root gave nothing: an update from a folder would have nothing to verify against"
fi
# The image's own keys are written under today's prefix and under the one
# they had before (the table's first earlier prefix): the agent or the
# installer that reads this file may be one from before, updating to this
# image or keeping it as an older version.
# shellcheck source=../scripts/lib/names
. "$TREE_SRC/scripts/lib/names"
{
    for p in "$PRODUCT_PREFIX" ${PRODUCT_EARLIER_PREFIXES%% *}; do
        printf '%s_OS_VERSION=%s\n%s_OS_BOOTS_KEPT=1\n%s_VERSION=%s\n' "$p" "$VERSION" "$p" "$p" "$(head -1 "$TREE_SRC/VERSION" | tr -d '[:space:]')"
    done
} > "$TREE/usr/lib/aerieos-os/release"
cat >> "$TREE/usr/lib/aerieos-os/release" <<REL
DEBIAN_SNAPSHOT=${SNAPSHOT}
BUILT=$(date -u -d "@$SOURCE_DATE_EPOCH" +%Y-%m-%dT%H:%M:%SZ)
REL
cp "$TREE/usr/lib/aerieos-os/release" "$OUT/$NAME.release"
# Every package in the image with its version: what the weekly
# rebuild compares against the last release's to say what moved.
# From mkosi's manifest, recorded before CleanPackageMetadata removes the
# package database the tree would otherwise carry; a tree that still has
# that database (one built with --from-tree, or by hand) is read directly.
MANIFEST="$OUT/mkosi/tree.manifest"
if [ -f "$MANIFEST" ]; then
    python3 -c 'import json, sys; [print(p["name"], p["version"]) for p in json.load(open(sys.argv[1]))["packages"]]' "$MANIFEST" | sort > "$OUT/$NAME.packages"
elif [ -f "$TREE/var/lib/dpkg/status" ]; then
    awk '/^Package: /{p=$2} /^Version: /{v=$2} /^$/{if(p!=""&&v!="")print p" "v; p="";v=""}' "$TREE/var/lib/dpkg/status" | sort > "$OUT/$NAME.packages"
else
    die "no package list: neither $MANIFEST nor the tree's dpkg status is there"
fi
if [ "$TREE_ONLY" = 1 ]; then say "tree at $TREE"; exit 0; fi

# ---- the slot: a squashfs, its kernel and initrd ----------------------------
need mksquashfs "squashfs-tools"
say "the root slot"
KERNEL="$(find "$TREE/boot" -maxdepth 1 -name 'vmlinuz-*' | sort -V | tail -1)"
INITRD="$(find "$TREE/boot" -maxdepth 1 -name 'initrd.img-*' | sort -V | tail -1)"
[ -f "$KERNEL" ] && [ -f "$INITRD" ] || die "the tree has no kernel and initrd under /boot"
cp "$KERNEL" "$OUT/$NAME.vmlinuz"; cp "$INITRD" "$OUT/$NAME.initrd"
rm -f "$OUT/$NAME.root.squashfs"
# What is left out is what is in those directories, never the directories:
# the initramfs moves /dev, /proc, /sys and /run onto the root, and with no
# mount point there the boot panics. Its times are SOURCE_DATE_EPOCH's, which
# mksquashfs reads itself and refuses beside -mkfs-time or -all-time.
mksquashfs "$TREE" "$OUT/$NAME.root.squashfs" -comp zstd -Xcompression-level 19 -xattrs -noappend -quiet \
    -wildcards -e 'proc/*' 'sys/*' 'dev/*' 'dev/.*' 'run/*' 'run/.*' 'tmp/*' 'tmp/.*' 'var/cache/apt/*' 'var/lib/apt/lists/*'
for d in dev proc sys run tmp; do
    unsquashfs -l "$OUT/$NAME.root.squashfs" "/$d" 2>/dev/null | grep -qx "squashfs-root/$d" \
        || die "the root squashfs has no /$d, so the boot would have nowhere to mount it"
done
SQ_MIB=$(( ($(stat -c %s "$OUT/$NAME.root.squashfs") + 1048575) / 1048576 ))
# Sealed: its dm-verity tree after it in the same file, the tree's root hash
# into the initrd that boots it (image/seal-root), so every copy of the slot
# made from here on, the disk's, the ISO's and an update's, is the root this
# initrd opens and a changed one is not.
need veritysetup "cryptsetup-bin"
need cpio "cpio"
say "the root's dm-verity tree"
bash "$HERE/seal-root" "$OUT/$NAME.root.squashfs" "$OUT/$NAME.initrd" > "$OUT/$NAME.verity"
grep -Eqx '[0-9a-f]{64}' "$OUT/$NAME.verity" || die "seal-root gave no root hash"
echo "   root hash $(cat "$OUT/$NAME.verity")"
SQ_MIB=$(( ($(stat -c %s "$OUT/$NAME.root.squashfs") + 1048575) / 1048576 ))
# A slot's size is fixed on every disk already installed, so the image is
# what fits: refused past it, and said from three quarters on, while there
# is still time to take something out.
[ "$SQ_MIB" -lt "$AERIE_SIZE_SLOT_MIB" ] || die "the root squashfs is ${SQ_MIB} MiB and a slot holds ${AERIE_SIZE_SLOT_MIB} on every installed disk: fewer packages"
echo "   the root is ${SQ_MIB} MiB of the ${AERIE_SIZE_SLOT_MIB} a slot holds"
if [ "$SQ_MIB" -ge $(( AERIE_SIZE_SLOT_MIB * 3 / 4 )) ]; then
    echo "::warning title=The root image is past three quarters of a slot::${SQ_MIB} MiB of ${AERIE_SIZE_SLOT_MIB}: an installed disk's slots never grow, so an image that outgrows one cannot be installed as an update"
fi

# ---- the disk ---------------------------------------------------------------
# Laid out by image/lay-disk on a loop device, the same script the installer
# on the ISO runs on a person's disk, so the two cannot differ.
for t in sfdisk losetup mkfs.vfat mkfs.ext4 grub-install xz partprobe; do need "$t" "the image workflow installs it (grub-efi-amd64-bin, grub-pc-bin, dosfstools, e2fsprogs, fdisk, xz-utils)"; done
say "the disk: ${NAME}.raw"
RAW="$OUT/$NAME.raw"
rm -f "$RAW" "$RAW.xz" "$OUT/$NAME.stick.raw" "$OUT/$NAME.stick.raw.xz"
TOTAL_MIB=$(( 1 + 1 + AERIE_SIZE_ESP_MIB + 2 * AERIE_SIZE_SLOT_MIB + AERIE_SIZE_DATA_MIB + 2 ))
truncate -s "${TOTAL_MIB}M" "$RAW"
LOOP="$(losetup --find --show --partscan "$RAW")"
trap 'losetup -d "$LOOP" 2>/dev/null || true' EXIT
bash "$HERE/lay-disk" "$LOOP" "$OUT/$NAME.root.squashfs" "$OUT/$NAME.vmlinuz" "$OUT/$NAME.initrd" "$OUT/$NAME.release" "$HERE/grub.cfg" --var "$TREE/var"
losetup -d "$LOOP"; trap - EXIT

# ---- the ISO --------------------------------------------------
# The same root, kernel and initrd on a medium a machine boots from (live-boot
# finds live/filesystem.squashfs), its menu offering the installer, which lays
# a disk out with the copy of lay-disk the image carries. grub-mkrescue
# makes it boot under UEFI and BIOS alike.
need grub-mkrescue "grub-common"
need xorriso "xorriso (and mtools, for the EFI image)"
say "the ISO: ${NAME}.iso"
ISO="$(mktemp -d)"
install -d "$ISO/live" "$ISO/boot/grub"
# A copy, not a link: xorriso takes a link into the medium as a link
# rather than the file it names.
cp "$OUT/$NAME.root.squashfs" "$ISO/live/filesystem.squashfs"
install -m 0644 "$OUT/$NAME.vmlinuz" "$ISO/live/vmlinuz"
install -m 0644 "$OUT/$NAME.initrd" "$ISO/live/initrd"
install -m 0644 "$OUT/$NAME.release" "$ISO/live/release"
install -m 0644 "$OUT/$NAME.verity" "$ISO/live/verity"
install -m 0644 "$HERE/iso-grub.cfg" "$ISO/boot/grub/grub.cfg"
# Its own words kept, and said when it fails: hidden, a failure was one line
# with no reason (seen in CI, 30 Oct). What follows -- is xorriso's own
# commands (-volid; -follow_links is none, which was the failure), the
# squashfs being a copy so nothing needs following.
if ! grub-mkrescue -o "$OUT/$NAME.iso" "$ISO" -- -volid "$(printf '%s' "$PRODUCT_SLUG" | tr '[:lower:]' '[:upper:]')_OS" > "$OUT/grub-mkrescue.log" 2>&1; then
    tail -n 25 "$OUT/grub-mkrescue.log" >&2
    die "grub-mkrescue did not make the ISO"
fi
rm -rf "$ISO"

# ---- the same disk for a hypervisor ---------------------------
# qcow2 for Proxmox, libvirt and other QEMU hosts; with --all-disks an OVA (a
# stream-optimized VMDK with its descriptor and manifest) for VMware and
# VirtualBox. Converted from the raw disk, never laid out again, so they
# cannot drift.
say "the VM disks"
need qemu-img "qemu-utils"
rm -f "$OUT/$NAME.ova" "$OUT/$NAME.ova.sha256" "$OUT/$NAME.raw.xz.sha256"
qemu-img convert -O qcow2 -c "$RAW" "$OUT/$NAME.qcow2"
[ "$ALL_DISKS" = 1 ] && {
OVA="$(mktemp -d)"
qemu-img convert -O vmdk -o subformat=streamOptimized "$RAW" "$OVA/$NAME-disk1.vmdk"
sed -e "s|@NAME@|$NAME|g" -e "s|@VMDK@|$NAME-disk1.vmdk|g" \
    -e "s|@VMDK_SIZE@|$(stat -c %s "$OVA/$NAME-disk1.vmdk")|g" -e "s|@CAPACITY@|$(stat -c %s "$RAW")|g" \
    "$HERE/ovf.xml" > "$OVA/$NAME.ovf"
( cd "$OVA" && { printf 'SHA256(%s)= %s\n' "$NAME.ovf" "$(sha256sum "$NAME.ovf" | cut -d' ' -f1)";
                 printf 'SHA256(%s)= %s\n' "$NAME-disk1.vmdk" "$(sha256sum "$NAME-disk1.vmdk" | cut -d' ' -f1)"; } > "$NAME.mf" \
  && tar -cf "$OUT/$NAME.ova" --owner=0 --group=0 --mtime="@$SOURCE_DATE_EPOCH" "$NAME.ovf" "$NAME.mf" "$NAME-disk1.vmdk" )
rm -rf "$OVA"
}
# The USB edition: the same disk with aerie_toram=1 in
# GRUB's environment, so a stick written from it runs from memory; the
# stick maker (tools/aerieos-stick.py) writes this one.
say "the stick: ${NAME}.stick.raw"
STICK="$OUT/$NAME.stick.raw"
cp --reflink=auto --sparse=always "$RAW" "$STICK"
LOOP="$(losetup --find --show --partscan "$STICK")"
trap 'losetup -d "$LOOP" 2>/dev/null || true' EXIT
MNT="$(mktemp -d)"
mount "${LOOP}p2" "$MNT"
grub-editenv "$MNT/grub/grubenv" set aerie_toram=1
umount "$MNT"; rmdir "$MNT"
losetup -d "$LOOP"; trap - EXIT
say "compressing"
# xz rather than zstd: a stick maker with nothing but Python's own library
# opens it on Windows, a Mac and Linux alike (lzma is in the standard library).
if [ "$ALL_DISKS" = 1 ]; then xz -q -T0 -6 "$RAW"; else rm -f "$RAW"; fi
xz -q -T0 -6 "$STICK"

# ---- the stamps -------------------------------------------------------------
( cd "$OUT" && for f in "$NAME.raw.xz" "$NAME.stick.raw.xz" "$NAME.iso" "$NAME.qcow2" "$NAME.ova" "$NAME.root.squashfs" "$NAME.vmlinuz" "$NAME.initrd" "$NAME.verity" "$NAME.release" "$NAME.packages"; do
    [ ! -f "$f" ] || sha256sum "$f" > "$f.sha256"; done )
say "done"
for f in "$OUT/$NAME".*; do printf '   %s  %s\n' "$(stat -c %s "$f")" "$(basename "$f")"; done
