"""The cases both USB stick makers pass (tools/stick-cases.json), run against
the Python one: the rule each decision follows is the data, so the .NET maker
for Windows is held to the same answers by its own run of the same file."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
CASES = json.load(open(os.path.join(ROOT, "tools", "stick-cases.json"), encoding="utf-8"))
NAMESPACE = {"dev": "aerieos-dev", "release": "aerieos-release", "other": "aerieos-dev"}


def load():
    spec = importlib.util.spec_from_file_location("stick_cases_maker", os.path.join(ROOT, "tools", "aerieos-stick.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Cases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = load()
        cls.d = tempfile.mkdtemp()
        cls.keys = {}
        for who in ("dev", "release", "other"):
            k = os.path.join(cls.d, who)
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", k], check=True, stdin=subprocess.DEVNULL)
            with open(k + ".pub", encoding="utf-8") as f:
                cls.keys[who] = f.read().split()[:2]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, True)

    def signers(self, names):
        return [f'{NAMESPACE[n]} namespaces="{NAMESPACE[n]}" {" ".join(self.keys[n])}' for n in names]

    def answer(self, case, got):
        if case["why"]:
            self.assertRegex(got, case["why"], case["case"])
        else:
            self.assertEqual(got, "", case["case"])

    def test_before_anything_is_fetched(self):
        for c in CASES["before"]:
            self.answer(c, self.m.may_be_signed(c["tag"], "the-image", self.signers(c["signers"])))

    def test_a_releases_signed_list(self):
        for c in CASES["signed"]:
            sums = os.path.join(self.d, "SHA256SUMS")
            with open(sums, "w", encoding="utf-8") as f:
                f.write("".join(f"{'a' * 64}  {n}\n" for n in c["listed"]))
            sig = sums + ".sig"
            if os.path.exists(sig):
                os.remove(sig)
            subprocess.run(["ssh-keygen", "-Y", "sign", "-q", "-f", os.path.join(self.d, c["sign_with"]),
                            "-n", NAMESPACE[c["sign_with"]], sums], check=True, stdin=subprocess.DEVNULL)
            _, _, why = self.m.judged(c["tag"], c["file"], self.signers(c["signers"]), sums, sig)
            self.answer(c, why)

    def test_the_disk(self):
        for c in CASES["disk"]:
            self.answer(c, self.m.disk_why({"id": "the disk", "system": c["system"], "removable": c["removable"]}))

    def test_the_sticks_size(self):
        for c in CASES["fits"]:
            self.answer(c, self.m.need_why(c["need"], c["size"]))

    def test_every_case_says_why_as_a_pattern(self):
        for kind in ("before", "signed", "disk", "fits"):
            for c in CASES[kind]:
                re.compile(c["why"])
                self.assertTrue(c["case"])


if __name__ == "__main__":
    unittest.main()
