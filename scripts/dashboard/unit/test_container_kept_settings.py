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


class Remove(unittest.TestCase):
    # Remove keeps the env of one made from an app, which its remake reads;
    # one written by hand, and a create that failed, lose theirs as before.
    def forget(self, from_app, keep):
        import tempfile
        from pathlib import Path
        d = Path(tempfile.mkdtemp())
        cdir, env = d / "containers" / "jellyfin", d / "devenv" / "jellyfin.env"
        cdir.mkdir(parents=True)
        env.parent.mkdir()
        env.write_text("PUID=1000\n")
        if from_app:
            (cdir / containers.APP_FILE).write_text("{}")
        dv = containers.devapp
        with mock.patch.object(dv, "containers_dir", lambda n: d / "containers" / n), \
                mock.patch.object(dv, "env_path", lambda n, i="main": d / "devenv" / f"{n}.env"), \
                mock.patch.object(dv, "_load", lambda: {"jellyfin": {}}), mock.patch.object(dv, "write_json", lambda *a: None):
            dv.forget_container("jellyfin", keep_app_env=keep)
        return cdir.exists(), env.exists()

    def test_an_apps_env_stays_for_its_remake(self):
        self.assertEqual(self.forget(True, True), (False, True))

    def test_a_written_ones_env_and_a_failed_creates_go(self):
        self.assertEqual(self.forget(False, True), (False, False))
        self.assertEqual(self.forget(True, False), (False, False))


if __name__ == "__main__":
    unittest.main()
