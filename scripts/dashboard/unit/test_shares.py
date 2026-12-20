"""SMB and NFS shares on the controller's own machine: the
agent reads its two files whole into the census and writes them whole from
the storage-share job, each argument held to its shape, each user to the
machine's and the path to a folder under a pool; the controller keeps the
census's shares to their shape and queues the job for the own machine alone."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import agentpkg  # noqa: E402

SMB = """# Written by AerieOS
[media]
    path = /mnt/tank/media
    browseable = yes
    read only = no
    guest ok = yes
    force user = nobody

[docs]
    path = /mnt/tank/docs
    read only = yes
    guest ok = no
    valid users = bbu-0a1b2c3d ada
"""
NFS = """# Written by AerieOS
/mnt/tank/media 192.168.1.0/24(rw,sync,no_subtree_check,root_squash) nas2(ro,sync,no_subtree_check,root_squash)
/mnt/tank/backup *(ro,sync,no_subtree_check,root_squash)
"""


class Job:
    def __init__(self):
        self.log = []

    def say(self, s):
        self.log.append(s)

    def step(self, s):
        self.log.append(f"[{s}]")

    def text(self):
        return "".join(self.log)


class TheAgent(unittest.TestCase):
    def setUp(self):
        self.agent = agentpkg.load("aerieos_agent_shares")
        self.sm = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".shares"]
        self.d = tempfile.mkdtemp()
        self.smb = os.path.join(self.d, "samba", "aerieos.conf")
        self.nfs = os.path.join(self.d, "exports.d", "aerieos.exports")
        os.makedirs(os.path.dirname(self.smb)); os.makedirs(os.path.dirname(self.nfs))
        open(self.smb, "w").write(SMB); open(self.nfs, "w").write(NFS)
        self.internal = os.path.join(self.d, "internal.json")
        self.env = {"AERIE_SMB_FILE": self.smb, "AERIE_NFS_FILE": self.nfs, "AERIE_SMB_MAIN": os.path.join(self.d, "smb.conf"), "AERIE_SHARES_INTERNAL": self.internal}
        sm = self.sm
        ran = self.ran = []

        class A(sm.SharesMixin):
            def _sh(self, job, argv, timeout=0, **kw):
                ran.append(argv)
                return 0

            def hello_again(self, why):
                self.said = why
        self.A = A

    def test_the_census_reads_both_files_as_one_list(self):
        with mock.patch.dict(os.environ, self.env):
            got = self.sm.shares_now()
        by = {s["name"]: s for s in got}
        self.assertEqual(set(by), {"media", "docs", "backup"})
        self.assertEqual(by["media"]["smb"], {"on": True, "guest": True, "ro": False, "tm": False, "users": [], "readers": []})
        self.assertEqual(by["media"]["nfs"], {"on": True, "ro": True, "clients": ["192.168.1.0/24", "nas2"]})
        self.assertEqual(by["docs"]["smb"]["users"], ["bbu-0a1b2c3d", "ada"])
        self.assertFalse(by["docs"]["nfs"]["on"])
        self.assertEqual((by["backup"]["smb"]["on"], by["backup"]["nfs"]["clients"]), (False, ["*"]))

    def run_job(self, cfg, users=("ada", "bbu-0a1b2c3d"), folders=("/mnt/tank/media", "/mnt/tank/docs", "/mnt/tank/photos")):
        job = Job()
        import pwd
        real_isdir = os.path.isdir
        with mock.patch.dict(os.environ, self.env), mock.patch.object(self.sm.os, "geteuid", return_value=0), \
             mock.patch.object(self.sm.os.path, "isdir", side_effect=lambda p: p in folders or (not p.startswith("/mnt/") and real_isdir(p))), \
             mock.patch.object(pwd, "getpwnam", side_effect=lambda u: u if u in users else (_ for _ in ()).throw(KeyError(u))), \
             mock.patch.object(self.sm.shutil, "which", side_effect=lambda n: "/usr/bin/" + n if n in ("smbcontrol", "exportfs") else None):
            state, code = self.A()._apply_storage_share(job, cfg)
        return state, code, job.text()

    def test_a_share_set_is_written_whole_and_the_daemons_told(self):
        state, code, text = self.run_job({"share": "set", "name": "photos", "path": "/mnt/tank/photos",
                                          "smb": {"on": True, "guest": False, "ro": False, "users": ["ada"]},
                                          "nfs": {"on": True, "ro": True, "clients": ["192.168.1.0/24"]}})
        self.assertEqual((state, code), ("succeeded", 0), text)
        smb, nfs = open(self.smb).read(), open(self.nfs).read()
        self.assertIn("[photos]\n    path = /mnt/tank/photos", smb)
        self.assertIn("valid users = ada", smb)
        self.assertIn("[media]", smb, "the shares before are kept")
        self.assertIn("/mnt/tank/photos 192.168.1.0/24(ro,sync,no_subtree_check,root_squash)", nfs)
        self.assertEqual([a[0] for a in self.ran], ["/usr/bin/smbcontrol", "/usr/bin/exportfs"])
        state, code, text = self.run_job({"share": "remove", "name": "media"})
        self.assertEqual(state, "succeeded", text)
        self.assertNotIn("[media]", open(self.smb).read())
        self.assertNotIn("/mnt/tank/media", open(self.nfs).read())

    def test_an_nfs_client_works_in_a_folder_made_for_the_share_as_nobody(self):
        # Mounted from a real client, its user was refused the folder: only
        # the client's root, squashed to nobody, could open it.
        nfs_on = {"on": True, "ro": False, "clients": ["10.0.0.5"]}
        off = {"on": False, "guest": False, "ro": False, "users": []}
        with mock.patch.object(self.sm, "_nobodys", lambda p: p.endswith("/made")), \
                mock.patch.object(self.sm, "_nobody_ids", lambda: (65534, 65534)):
            _smb, nfs = self.sm.render([{"name": "made", "path": "/mnt/tank/made", "smb": off, "nfs": nfs_on},
                                        {"name": "theirs", "path": "/mnt/tank/theirs", "smb": off, "nfs": nfs_on}])
        self.assertIn("/mnt/tank/made 10.0.0.5(rw,sync,no_subtree_check,all_squash,anonuid=65534,anongid=65534)", nfs)
        self.assertIn("/mnt/tank/theirs 10.0.0.5(rw,sync,no_subtree_check,root_squash)", nfs, "a folder that was somebody's keeps its owners")

    def test_a_share_with_a_space_in_its_name_is_served_and_read_back(self):
        # Another NAS names one TV Shows; a doubled space, a
        # quote or a newline is still refused.
        state, code, text = self.run_job({"share": "set", "name": "TV Shows", "path": "/mnt/tank/TV Shows",
                                          "smb": {"on": True, "guest": True, "ro": False, "users": []},
                                          "nfs": {"on": True, "ro": False, "clients": ["*"]}},
                                         folders=("/mnt/tank/media", "/mnt/tank/docs", "/mnt/tank/TV Shows"))
        self.assertEqual((state, code), ("succeeded", 0), text)
        self.assertIn("[TV Shows]\n    path = /mnt/tank/TV Shows\n", open(self.smb).read())
        self.assertIn('"/mnt/tank/TV Shows" *(rw,', open(self.nfs).read())
        with mock.patch.dict(os.environ, self.env):
            got = {x["name"]: x for x in self.sm.shares_now()}
        self.assertEqual((got["TV Shows"]["path"], got["TV Shows"]["nfs"]["on"]), ("/mnt/tank/TV Shows", True))
        for name, path in (("TV  Shows", "/mnt/tank/TV Shows"), ("TV Shows ", "/mnt/tank/TV Shows"),
                           ("TV", "/mnt/tank/TV\nShows"), ("TV", '/mnt/tank/TV"x')):
            state, _c, text = self.run_job({"share": "set", "name": name, "path": path, "smb": {"on": True, "guest": True}},
                                           folders=())
            self.assertEqual(state, "failed", (name, path, text))
        import nodes
        self.assertIsNotNone(nodes._share_cfg({"smb": True}, {"share": "set", "name": "TV Shows", "path": "/mnt/user/TV Shows",
                                                              "smb": {"on": True, "guest": True}})[0])
        self.assertIsNone(nodes._share_cfg({"smb": True}, {"share": "set", "name": "TV  Shows", "path": "/mnt/user/x"})[0])

    def test_the_merged_trees_top_folders_are_listed(self):
        adopt = agentpkg.load("aerieos_agent_shares_folders").module("adopt")
        d = tempfile.mkdtemp()
        for n in ("TV Shows", "appdata", ".Recycle.Bin", "bad\nname"):
            os.makedirs(os.path.join(d, n))
        open(os.path.join(d, "file.txt"), "w").close()
        self.assertEqual(adopt.top_folders(d), ["TV Shows", "appdata"])
        self.assertEqual(adopt.top_folders(os.path.join(d, "none")), [])

    def test_a_time_machine_target_is_said_to_the_finder_and_read_back(self):
        vfs = os.path.join(self.d, "vfs")
        os.makedirs(vfs)
        for m in ("catia", "fruit", "streams_xattr"):
            open(os.path.join(vfs, m + ".so"), "w").close()
        patch = mock.patch.dict(os.environ, {"AERIE_SAMBA_VFS": vfs})
        patch.start()
        self.addCleanup(patch.stop)
        smb, _nfs = self.sm.render([{"name": "tm", "path": "/mnt/tank/tm", "smb": {"on": True, "guest": False, "ro": False, "tm": True, "users": ["bbu-0a1b2c3d"]},
                                     "nfs": {"on": False, "ro": False, "clients": []}}])
        self.assertIn("vfs objects = catia fruit streams_xattr", smb)
        self.assertIn("fruit:time machine = yes", smb)
        open(self.smb, "w").write(smb)
        with mock.patch.dict(os.environ, self.env):
            got = self.sm.shares_now()
        self.assertEqual((got[0]["name"], got[0]["smb"]["tm"]), ("tm", True))
        smb, _nfs = self.sm.render([{"name": "plain", "path": "/mnt/tank/p", "smb": {"on": True, "guest": True, "ro": False, "tm": False, "users": [], "readers": []},
                                     "nfs": {"on": False, "ro": False, "clients": []}}])
        self.assertNotIn("time machine", smb)

    def test_a_machine_without_samba_s_vfs_modules_names_none_so_the_share_opens(self):
        # Debian and Ubuntu ship them apart from samba: a share naming one
        # Samba cannot load is refused to every client.
        vfs = os.path.join(self.d, "novfs")
        os.makedirs(vfs)
        row = [{"name": "tm", "path": "/mnt/tank/tm", "smb": {"on": True, "guest": False, "ro": False, "tm": True, "users": ["bbu-0a1b2c3d"]},
                "nfs": {"on": False, "ro": False, "clients": []}}]
        with mock.patch.dict(os.environ, {"AERIE_SAMBA_VFS": vfs}):
            smb, _nfs = self.sm.render(row)
        self.assertNotIn("vfs objects", smb)
        self.assertNotIn("fruit:", smb)
        self.assertIn("valid users = bbu-0a1b2c3d", smb)
        # catia alone: it is named, and fruit's settings are not.
        open(os.path.join(vfs, "catia.so"), "w").close()
        with mock.patch.dict(os.environ, {"AERIE_SAMBA_VFS": vfs}):
            smb, _nfs = self.sm.render(row)
        self.assertIn("vfs objects = catia\n", smb)
        self.assertNotIn("fruit:", smb)

    def test_an_older_agent_s_share_file_is_written_again_as_this_one_writes(self):
        # An agent before samba-vfs-modules was known named all three modules
        # on a machine without them; today's writes them again at its start,
        # so the share opens with nothing for the person to do.
        novfs = os.path.join(self.d, "novfs2")
        os.makedirs(novfs)
        old = ("# Written by AerieOS (the Storage page): every share here is one it makes. Do not edit; the page writes it whole.\n"
               "[Media]\n    path = /mnt/tank/Media\n    browseable = yes\n    read only = no\n    guest ok = no\n"
               "    valid users = bbu-0a1b2c3d\n    vfs objects = catia fruit streams_xattr\n    fruit:metadata = stream\n\n")
        open(self.smb, "w").write(old)
        open(self.nfs, "w").write("# Written by AerieOS (the Storage page): do not edit; the page writes it whole.\n")
        with mock.patch.dict(os.environ, {**self.env, "AERIE_SAMBA_VFS": novfs}):
            self.assertTrue(self.sm.shares_again())
            now = open(self.smb).read()
            self.assertNotIn("vfs objects", now)
            self.assertIn("valid users = bbu-0a1b2c3d", now)
            self.assertIn("path = /mnt/tank/Media", now)
            self.assertFalse(self.sm.shares_again(), "written as today's agent writes it, it is left alone after")

    def test_a_doubled_include_is_made_one(self):
        main = os.path.join(self.d, "smb2.conf")
        with open(main, "w") as f:
            f.write("[global]\n   username map = /m/map\n\n[printers]\n   path = /x\n\n# AerieOS: the shares the Storage page makes.\ninclude = /s/file\n   include = /s/file\n")
        with mock.patch.dict(os.environ, {"AERIE_SMB_MAP": "/m/map", "AERIE_SMB_FILE": "/s/file"}):
            self.assertTrue(self.sm._samba_hooks(main))
        text = open(main).read()
        self.assertEqual(text.count("include = /s/file"), 1, text)
        self.assertIn("[printers]", text)

    def test_the_accounts_smb_passwords_are_imported_once_per_change_and_the_gone_removed(self):
        sm = self.sm
        a = self.A(); a.state = {}
        runs = []
        users_file = os.path.join(self.d, "smbusers")
        fake_pw = {"bbu-0a1b2c3d": mock.Mock(pw_uid=1001)}

        def run(argv, **kw):
            runs.append(argv)
            if argv[0] == "useradd":
                fake_pw[argv[-1]] = mock.Mock(pw_uid=1002)
            if argv[:2] == ["/usr/bin/pdbedit", "-i"]:
                runs.append(("file", open(users_file).read()))
            return mock.Mock(returncode=0, stderr="", stdout="")

        def getpwnam(n):
            if n in fake_pw:
                return fake_pw[n]
            raise KeyError(n)
        rows = [{"user": "bbu-0a1b2c3d", "nt": "8846f7eaee8fb117ad06bdd830b7586c"}, {"user": "bbu-deadbeef", "nt": "31D6CFE0D16AE931B73C59D7E0C089C0"},
                {"user": "root", "nt": "31D6CFE0D16AE931B73C59D7E0C089C0"}, {"user": "bbu-00000000", "nt": "junk"}]
        with mock.patch.dict(os.environ, {"AERIE_SMB_USERS_FILE": users_file}), mock.patch.object(sm.shutil, "which", return_value="/usr/bin/pdbedit"), \
             mock.patch.object(sm.os, "geteuid", return_value=0), mock.patch.object(sm.subprocess, "run", side_effect=run), \
             mock.patch.object(sm, "save_state"), mock.patch("pwd.getpwnam", side_effect=getpwnam), \
             mock.patch.object(self.A, "_out", create=True, return_value="bbu-0a1b2c3d:1001:\nbbu-feedface:1003:\nnobody:65534:\n"):
            a.smb_users_want(rows)
            n = len(runs)
            a.smb_users_want(rows)
            self.assertEqual(len(runs), n, "the same set again does nothing")
        # The missing user made, the gone one removed, the file imported with both hashes upper-case, and removed after.
        self.assertEqual([r for r in runs if r[0] == "useradd"][0][-1], "bbu-deadbeef")
        self.assertIn(["/usr/bin/pdbedit", "-x", "-u", "bbu-feedface"], runs)
        text = [r[1] for r in runs if isinstance(r, tuple)][0]
        # X and a real time: LCT-00000000 tells Samba the password must change
        # first, which no share client can do.
        self.assertRegex(text, r"\Abbu-0a1b2c3d:1001:X{32}:8846F7EAEE8FB117AD06BDD830B7586C:\[UX {9}\]:LCT-[0-9A-F]{8}:\n")
        self.assertRegex(text, r"\nbbu-deadbeef:1002:X{32}:31D6CFE0D16AE931B73C59D7E0C089C0:\[UX {9}\]:LCT-[0-9A-F]{8}:\n\Z")
        self.assertNotIn("LCT-00000000", text)
        self.assertFalse(os.path.exists(users_file))
        self.assertTrue(a.state.get("smb_users_sig"))

    def test_an_accounts_user_the_share_names_is_made_here_when_missing(self):
        # A share adopted from another system
        # named a person who had never signed in, so their bbu- user was not
        # here yet and the whole share was refused; it is made at share time.
        made = []

        def run(argv, **kw):
            made.append(argv)
            return mock.Mock(returncode=0, stderr="", stdout="")
        with mock.patch.object(self.sm.subprocess, "run", side_effect=run):
            state, code, text = self.run_job({"share": "set", "name": "photos", "path": "/mnt/tank/photos",
                                              "smb": {"on": True, "users": ["bbu-0a1b2c3d", "bbu-deadbeef"]}})
        self.assertEqual((state, code), ("succeeded", 0), text)
        self.assertEqual([a[-1] for a in made if a[0] == "useradd"], ["bbu-deadbeef"], "the missing one made, the one here left")
        self.assertIn("-G", made[0]); self.assertIn("bbu", made[0])
        self.assertIn("bbu-deadbeef made here for the share: they reach it over SMB once their password is set on Profile", text)
        self.assertIn("valid users = bbu-0a1b2c3d bbu-deadbeef", open(self.smb).read())
        # One useradd cannot make: said, nothing written.
        before = open(self.smb).read()
        with mock.patch.object(self.sm.subprocess, "run", return_value=mock.Mock(returncode=1, stderr="useradd: UID range exhausted", stdout="")):
            state, code, text = self.run_job({"share": "set", "name": "more", "path": "/mnt/tank/photos", "smb": {"on": True, "users": ["bbu-feedface"]}})
        self.assertEqual(state, "failed")
        self.assertIn("could not be made: useradd: UID range exhausted", text)
        self.assertEqual(open(self.smb).read(), before)

    def test_samba_is_told_of_the_shares_file_and_the_names_map_once(self):
        # The image's smb.conf includes neither.
        main = os.path.join(self.d, "smb.conf")
        with open(main, "w") as f:
            f.write("[global]\n   workgroup = WORKGROUP\n\n[printers]\n   path = /x\n")
        with mock.patch.dict(os.environ, {"AERIE_SMB_MAP": "/m/map", "AERIE_SMB_FILE": "/s/file"}):
            self.assertTrue(self.sm._samba_hooks(main))
            once = open(main).read()
            self.assertTrue(self.sm._samba_hooks(main))
        self.assertEqual(open(main).read(), once, "a second time writes nothing more")
        lines = once.split("\n")
        self.assertEqual(lines[1], "   username map = /m/map", "the map is [global]'s")
        self.assertEqual(lines[-2], "   include = /s/file", "the include comes last, since it starts sections of its own")
        # The shares feature's install writes the include flush left: that
        # one is the include, and no second is added beside it.
        with open(main, "w") as f:
            f.write("[global]\n   workgroup = WORKGROUP\n\n[printers]\n   path = /x\n\n# AerieOS: the shares the Storage page makes.\ninclude = /s/file\n")
        with mock.patch.dict(os.environ, {"AERIE_SMB_MAP": "/m/map", "AERIE_SMB_FILE": "/s/file"}):
            self.assertTrue(self.sm._samba_hooks(main))
        self.assertEqual(open(main).read().count("include = /s/file"), 1, "an include written flush left is not written again")

    def test_a_shares_missing_folder_is_made_only_on_a_disk_the_machine_has(self):
        # The Storage page says it is made; never on the root's tmpfs.
        sm = self.sm
        base = os.path.join(self.d, "pool")
        os.makedirs(base)
        base = os.path.realpath(base)
        roots = mock.patch.object(sm, "ROOTS", (os.path.realpath(self.d) + "/",))
        with roots, mock.patch.object(sm.os.path, "ismount", lambda p: False):
            self.assertIn("not on a disk", sm._make_folder(os.path.join(base, "media")))
        self.assertFalse(os.path.exists(os.path.join(base, "media")))
        me = mock.Mock(pw_uid=os.getuid()); grp = mock.Mock(gr_gid=os.getgid())
        with roots, mock.patch.object(sm.os.path, "ismount", lambda p: p == base), mock.patch("pwd.getpwnam", return_value=me), mock.patch("grp.getgrnam", return_value=grp):
            self.assertEqual(sm._make_folder(os.path.join(base, "media")), "")
            self.assertEqual(sm._make_folder(os.path.join(base, "films", "old")), "")
        self.assertEqual(os.stat(os.path.join(base, "media")).st_mode & 0o777, 0o770)
        self.assertEqual(os.stat(os.path.join(base, "films", "old")).st_mode & 0o777, 0o770)
        self.assertEqual(os.stat(os.path.join(base, "films")).st_mode & 0o777, 0o755, "a folder on the way is not the share's")

    def test_a_shares_missing_folder_behind_a_link_out_of_the_disks_is_not_made(self):
        # A link is a share's user's to leave: nothing is made, and nothing
        # changes hands, where it points.
        sm = self.sm
        base, out = os.path.realpath(os.path.join(self.d, "pool")), tempfile.mkdtemp()
        os.makedirs(base)
        os.symlink(out, os.path.join(base, "elsewhere"))
        me = mock.Mock(pw_uid=os.getuid()); grp = mock.Mock(gr_gid=os.getgid())
        with mock.patch.object(sm, "ROOTS", (os.path.realpath(self.d) + "/",)), mock.patch.object(sm.os.path, "ismount", lambda p: True), \
                mock.patch("pwd.getpwnam", return_value=me), mock.patch("grp.getgrnam", return_value=grp), \
                mock.patch.object(sm.os, "chown") as by_path:
            self.assertIn("a link out of", sm._make_folder(os.path.join(base, "elsewhere", "media")))
            self.assertEqual(os.listdir(out), [])
            # One swapped in as the folders are made is not followed either.
            real = os.mkdir

            def swapped(name, mode=0o777, dir_fd=None):
                real(name, mode, dir_fd=dir_fd)
                if name == "a":
                    os.rmdir(os.path.join(base, "a"))
                    os.symlink(out, os.path.join(base, "a"))
            with mock.patch.object(sm.os, "mkdir", side_effect=swapped):
                self.assertIn("could not be made", sm._make_folder(os.path.join(base, "a", "b")))
            self.assertEqual(os.listdir(out), [])
        by_path.assert_not_called()

    def test_a_share_with_no_export_is_a_share_samba_never_hears_of(self):
        # Internal until it is exported.
        state, code, text = self.run_job({"share": "set", "name": "photos", "path": "/mnt/tank/photos", "smb": {"on": False}, "nfs": {"on": False}})
        self.assertEqual((state, code), ("succeeded", 0), text)
        self.assertIn("internal, not exported", text)
        self.assertNotIn("[photos]", open(self.smb).read())
        self.assertNotIn("/mnt/tank/photos", open(self.nfs).read())
        with mock.patch.dict(os.environ, self.env):
            by = {x["name"]: x for x in self.sm.shares_now()}
        self.assertEqual(by["photos"]["path"], "/mnt/tank/photos")
        self.assertFalse(by["photos"]["smb"]["on"] or by["photos"]["nfs"]["on"])
        # Exported later, it is one share, and no longer the internal list's.
        state, _, text = self.run_job({"share": "set", "name": "photos", "path": "/mnt/tank/photos", "smb": {"on": True, "guest": True}})
        self.assertEqual(state, "succeeded", text)
        self.assertIn("[photos]", open(self.smb).read())
        self.assertEqual(json.load(open(self.internal)), [])
        state, _, _ = self.run_job({"share": "remove", "name": "photos"})
        self.assertEqual(state, "succeeded")
        with mock.patch.dict(os.environ, self.env):
            self.assertNotIn("photos", [x["name"] for x in self.sm.shares_now()])

    def test_private_says_each_person_and_secure_lets_everybody_read(self):
        state, _, text = self.run_job({"share": "set", "name": "fam", "path": "/mnt/tank/photos",
                                       "smb": {"on": True, "guest": False, "users": ["ada"], "readers": ["bob"]}}, users=("ada", "bob"))
        self.assertEqual(state, "succeeded", text)
        smb = open(self.smb).read()
        self.assertIn("valid users = ada bob", smb)
        self.assertIn("read list = bob", smb)
        with mock.patch.dict(os.environ, self.env):
            got = {x["name"]: x for x in self.sm.shares_now()}["fam"]["smb"]
        self.assertEqual((got["users"], got["readers"], got["guest"]), (["ada"], ["bob"], False), "read back as it was asked")
        state, _, text = self.run_job({"share": "set", "name": "fam", "path": "/mnt/tank/photos",
                                       "smb": {"on": True, "guest": True, "users": ["ada"]}}, users=("ada", "bob"))
        self.assertEqual(state, "succeeded", text)
        smb = open(self.smb).read()
        self.assertIn("write list = ada", smb)
        with mock.patch.dict(os.environ, self.env):
            got = {x["name"]: x for x in self.sm.shares_now()}["fam"]["smb"]
        self.assertEqual((got["users"], got["guest"]), (["ada"], True))

    def test_what_is_refused_writes_nothing(self):
        before = open(self.smb).read()
        for cfg, why in (({"share": "set", "name": "x", "path": "/home/ada", "smb": {"on": True, "guest": True}}, "under /mnt or /srv"),
                         ({"share": "set", "name": "x", "path": "/mnt/tank/nope", "smb": {"on": True, "guest": True}}, "not on a disk"),
                                                  ({"share": "set", "name": "x", "path": "/mnt/tank/photos", "smb": {"on": True, "users": ["zed"]}}, "not a user this machine has"),
                         ({"share": "set", "name": "x", "path": "/mnt/tank/photos", "smb": {"on": True, "users": []}}, "takes the users"),
                         ({"share": "set", "name": "x", "path": "/mnt/tank/photos", "nfs": {"on": True, "clients": ["bad client"]}}, "not a client"),
                         ({"share": "set", "name": "x", "path": "/mnt/tank/media", "smb": {"on": True, "guest": True}}, "shared already under another name"),
                         ({"share": "remove", "name": "nope"}, "no share called"),
                         ({"share": "set", "name": "bad name!", "path": "/mnt/tank/photos"}, "not a share name")):
            self.ran.clear()
            state, code, text = self.run_job(cfg)
            self.assertEqual(state, "failed", cfg)
            self.assertIn(why, text, cfg)
        self.assertEqual(open(self.smb).read(), before)
        self.assertEqual(self.ran, [])


class SambaOwn(unittest.TestCase):
    def test_samba_s_own_section_names_are_never_a_share(self):
        # [global] in the included file reopened Samba's own
        # section, its path, guest ok and force user every share's after it.
        sh = agentpkg.load("aerieos_agent_shares_names").module("shares")
        for bad in ("global", "Global", "HOMES", "printers"):
            self.assertFalse(sh.name_ok(bad), bad)
        for good in ("media", "TV Shows", "globals", "home"):
            self.assertTrue(sh.name_ok(good), good)
        text = sh.render([{"name": "global", "path": "/mnt/user/x", "smb": {"on": True, "ro": False, "guest": True, "users": []},
                           "nfs": {"on": False}}])[0]
        self.assertNotIn("[global]", text)


class TheController(unittest.TestCase):
    def test_the_census_keeps_each_share_to_its_shape(self):
        import nodes
        got = nodes._census({"shares": [{"name": "media", "path": "/mnt/tank/media<b>", "smb": {"on": True, "guest": "yes", "ro": False, "users": ["ada", 7]},
                                         "nfs": {"on": True, "ro": True, "clients": ["192.168.1.0/24"]}}, {"name": "bad  name"}]})
        self.assertEqual(got["shares"], [{"name": "media", "path": "/mnt/tank/mediab", "smb": {"on": True, "guest": False, "ro": False, "tm": False, "users": ["ada"], "readers": []},
                                          "nfs": {"on": True, "ro": True, "clients": ["192.168.1.0/24"]}}])

    def test_the_verb_is_the_own_machines(self):
        import nodes
        nodes.configure(state=tempfile.mkdtemp())
        self.assertEqual(nodes.node_storage_share("user:t", "n_none", {"share": "remove", "name": "x"})["error"], "no such node")

    def test_a_restored_machines_shares_are_served_again_at_its_hello(self):
        # A configuration restored onto the machine it came from: the shares
        # it served (kept by the restore's carry) are served again, in one
        # job, at its first hello as itself; one it serves already is left.
        import nodes
        state = tempfile.mkdtemp()
        nodes.configure(state=state)
        kept = [{"name": "Media", "path": "/mnt/tank/Media", "smb": {"on": True, "users": ["bbu-0a1b2c3d"]}, "nfs": {"on": False}},
                {"name": "Backups", "path": "/mnt/tank/Backups", "smb": {"on": True, "users": ["bbu-0a1b2c3d"]}, "nfs": {"on": False}}]
        f = os.path.join(state, nodes.RESHARE)
        open(f, "w").write(json.dumps({"node": "n_was", "shares": kept}))
        sent = []
        with mock.patch.object(nodes, "node_storage_share", lambda who, nid, req: sent.append((who, nid, req)) or {"ok": True}):
            nodes.reshare_due("n_other", {"shares": []})
            self.assertEqual(sent, [], "another node's hello is not this one's")
            nodes.reshare_due("n_was", {"shares": [{"name": "Backups"}]})
        self.assertEqual([(w, n, r["share"], [s["name"] for s in r["shares"]]) for w, n, r in sent], [("restore", "n_was", "set-many", ["Media"])])
        self.assertFalse(os.path.exists(f), "served once")
        # A job that could not be queued is tried at the next hello, three times at most.
        open(f, "w").write(json.dumps({"node": "n_was", "shares": kept}))
        with mock.patch.object(nodes, "node_storage_share", lambda *a: {"error": "not reachable"}):
            for _ in range(3):
                nodes.reshare_due("n_was", {"shares": []})
        self.assertFalse(os.path.exists(f))

    def test_a_second_record_of_this_machine_is_retired_at_its_hello(self):
        # A restore from before the machine took its record back left two:
        # at the live one's hello, the other own record with its fingerprint
        # is retired; another machine's, a node of no fingerprint and one
        # already retired are left.
        import nodes
        nodes.configure(state=tempfile.mkdtemp())
        own = {"kind": "agent", "config": {"own": True}, "state": "online"}
        rows = [{**own, "id": "n_live", "reported": {"machine": "abc"}},
                {**own, "id": "n_twin", "reported": {"machine": "abc"}},
                {**own, "id": "n_gone", "state": "retired", "reported": {"machine": "abc"}},
                {**own, "id": "n_blank", "reported": {}},
                {**own, "id": "n_far", "config": {}, "reported": {"machine": "abc"}},
                {**own, "id": "n_else", "reported": {"machine": "xyz"}}]
        done = []
        with mock.patch.object(nodes, "node_list", lambda all=False: rows), \
                mock.patch.object(nodes, "node_state", lambda who, nid, st: done.append((who, nid, st)) or {"ok": True}):
            nodes.twins_retired("n_live", {"machine": "abc"})
            nodes.twins_retired("n_live", {})
        self.assertEqual(done, [("system", "n_twin", "retired")])


if __name__ == "__main__":
    unittest.main()
