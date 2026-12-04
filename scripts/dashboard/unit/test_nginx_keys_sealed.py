"""A private key nginxproxy.py keeps is sealed at rest under the install
key: a certificate's for a node's nginx, and the ACME account's. Each was a
PEM file anybody who read /config read whole. It is opened to be sent to
the node and to sign a request, the keys already on disk are sealed at the
next start, and with no install key everything is as it was."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import nginxproxy as npx  # noqa: E402
import sealtext  # noqa: E402
import signing  # noqa: E402

KEY = b"an install key for the nginx keys' test, long enough"


def write_json(path, d):
    import json
    with open(path, "w") as f:
        json.dump(d, f)


class Sealed(unittest.TestCase):
    def setUp(self):
        if not shutil.which("openssl"):
            self.skipTest("no openssl here to make a certificate with")
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=www.example.com",
                        "-keyout", str(self.tmp / "k.pem"), "-out", str(self.tmp / "c.pem")], capture_output=True, check=True)
        self.cert, self.key = (self.tmp / "c.pem").read_text(), (self.tmp / "k.pem").read_text()
        self.state = self.tmp / "config"
        self.state.mkdir()
        self.master = mock.patch.object(signing, "MASTER", KEY)
        self.master.start()
        self.addCleanup(self.master.stop)
        self.configure(True)

    def configure(self, keyed):
        npx.configure(state=self.state, write_json=write_json, node_list=lambda: [], node_name=lambda nid: nid, taken_ports=lambda *a: [],
                      **(dict(seal_fn=signing.seal, unseal_fn=signing.unseal, sealing_fn=lambda: True) if keyed else {}))
        self.addCleanup(npx.configure, state=self.state, write_json=write_json, node_list=lambda: [], node_name=lambda nid: nid,
                        taken_ports=lambda *a: [])

    def kept(self):
        return [(f, f.read_text()) for f in npx._key_files()]

    def test_a_certificates_key_is_sealed_at_rest_and_opened_for_the_node(self):
        npx.save_routes("n1", [{"host": "www.example.com", "path": "/", "port": 8080, "tls": True}])
        self.assertEqual(npx.set_cert("n1", self.cert, self.key)["host"], "www.example.com")
        (f, raw), = self.kept()
        self.assertTrue(sealtext.is_sealed(raw.strip()) and "PRIVATE KEY" not in raw, raw[:40])
        self.assertEqual(f.stat().st_mode & 0o777, 0o600)
        self.assertEqual(npx._read_cert("n1", "www.example.com")[1].strip(), self.key.strip(), "opened whole for the compose file")
        text = npx.compose_text("n1", npx.record("n1"))
        self.assertIn("PRIVATE KEY", text, "the node is sent the key itself, as nginx loads it")
        self.assertNotIn("sealed:", text)

    def test_the_keys_already_there_are_sealed_at_the_next_start_and_again_on_a_keys_change(self):
        self.configure(False)
        npx.set_cert("n1", self.cert, self.key)
        (self.state / "nginx" / "acme-account.pem").write_text(self.key)
        self.assertTrue(all("PRIVATE KEY" in raw for _f, raw in self.kept()), "with no install key they are as they were")
        self.assertEqual(npx.seal_all(), 0, "and a pass with no key seals nothing")
        self.configure(True)
        self.assertEqual(npx.kept_keys(), [{"name": "the account certificates are asked for with", "sealed": False},
                                           {"name": "www.example.com on n1", "sealed": False}], "the Keys page is told whose each is, and that it is open")
        self.assertEqual(npx.seal_all(), 2, "the certificate's and the ACME account's")
        self.assertEqual([k["sealed"] for k in npx.kept_keys()], [True, True])
        self.assertTrue(all(sealtext.is_sealed(raw.strip()) for _f, raw in self.kept()))
        self.assertEqual(npx.seal_all(), 0, "sealed already: left alone")
        before = [raw for _f, raw in self.kept()]
        self.assertEqual(npx.seal_all(again=True), 2, "a key's change seals each once more")
        self.assertNotEqual(before, [raw for _f, raw in self.kept()])
        self.assertEqual(npx._read_cert("n1", "www.example.com")[1].strip(), self.key.strip())
        self.assertEqual(npx._acme_account_pem().strip(), self.key.strip())

    def test_the_acme_accounts_key_is_made_sealed(self):
        with mock.patch.dict(sys.modules, {"acme": mock.Mock(account_key_new=lambda: self.key)}):
            pem = npx._acme_account_pem()
        self.assertEqual(pem, self.key)
        raw = (self.state / "nginx" / "acme-account.pem").read_text()
        self.assertTrue(sealtext.is_sealed(raw.strip()) and "PRIVATE KEY" not in raw)
        self.assertEqual(npx._acme_account_pem().strip(), self.key.strip(), "read back opened")

    def test_a_key_sealed_under_another_install_key_is_left_and_reads_as_none(self):
        npx.set_cert("n1", self.cert, self.key)
        (_f, raw), = self.kept()
        with mock.patch.object(signing, "MASTER", b"another install key, as long as the first one is"):
            self.assertEqual(npx._read_cert("n1", "www.example.com")[1], "", "no key, never the seal's own text")
            self.assertEqual(npx.seal_all(again=True), 0, "what does not open is not sealed again as nothing")
        self.assertEqual(self.kept()[0][1], raw)


if __name__ == "__main__":
    unittest.main()
