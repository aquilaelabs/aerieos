# The appliance disk's partitions, one place for every number
# the image's parts share: build.sh lays the disk out by them, the initramfs
# script mounts by them, fstab names the ESP by one, grub.cfg boots a slot by
# one, and test_image.py holds the three copies to this file. A partition's
# UUID is fixed, the same on every stick and every installed disk, so a slot
# is found by what it is rather than by where a firmware put it; two
# AerieOS disks in one machine are not a case the appliance serves.
#
# shellcheck disable=SC2034  # read by the scripts that source it
AERIE_PART_BIOS=6a5c2f3e-0b7d-4b2a-9c1e-b0b1de5b0e00   # GRUB's BIOS core, 1 MiB
AERIE_PART_ESP=6a5c2f3e-0b7d-4b2a-9c1e-b0b1de5b0e01    # the ESP: GRUB, its env, each slot's kernel
AERIE_PART_ROOT_A=6a5c2f3e-0b7d-4b2a-9c1e-b0b1de5b0e0a # root slot A, a squashfs
AERIE_PART_ROOT_B=6a5c2f3e-0b7d-4b2a-9c1e-b0b1de5b0e0b # root slot B, empty until an update
AERIE_PART_DATA=6a5c2f3e-0b7d-4b2a-9c1e-b0b1de5b0e0d   # /var, and under it /etc's changes
AERIE_ESP_FSUUID=BB00-B007                             # the ESP's FAT serial, what GRUB searches for
AERIE_ESP_LABEL=AERIEBOOT
AERIE_DATA_LABEL=aeriedata
# The ESP's and a slot's size are for good: every disk already installed has
# them, and an update writes a slot where it is. An image is built to fit
# (build.sh), and these two numbers do not move (test_image.py).
AERIE_SIZE_ESP_MIB=512
AERIE_SIZE_SLOT_MIB=4096
AERIE_SIZE_DATA_MIB=2048
