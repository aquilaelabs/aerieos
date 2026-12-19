"""A container removed keeps its env file and data for a remake (Remove says
so); New container on its app, under the name that is free again, starts
from that env (containers.kept_settings), so the remake runs as the account
that owns the data it finds. A name still in use, or one with no env kept,
gives nothing."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import containers  # noqa: E402

ENVS = {"jellyfin": "DATA=/mnt/tank/apps/jellyfin\nMEDIA='/mnt/tank/Media'\nPUID=1000\nPGID=1000\n# a note\nnot a line\nPORT=8096\n",
        "immich": "PUID=1000\n", "plex": ""}


class Kept(unittest.TestCase):
    def kept(self, names, used=("immich",)):
        with mock.patch.object(containers.devapp, "read_env", lambda p, i="main": ENVS.get(p, "")), \
                mock.patch.object(containers, "name_free", lambda n: f"{n} already exists here" if n in used else ""):
            return containers.kept_settings(names)

    def test_a_removed_apps_settings_are_offered_for_its_remake(self):
        self.assertEqual(self.kept(["jellyfin", "immich", "plex", "sonarr", "Jelly Fin!", ""]),
                         {"jellyfin": {"DATA": "/mnt/tank/apps/jellyfin", "MEDIA": "/mnt/tank/Media", "PUID": "1000", "PGID": "1000", "PORT": "8096"}})

    def test_a_name_in_use_is_its_own_containers_not_a_remakes(self):
        self.assertEqual(self.kept(["jellyfin"], used=("jellyfin",)), {})


if __name__ == "__main__":
    unittest.main()
