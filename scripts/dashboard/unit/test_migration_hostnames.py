"""Migration 0061: the one list of nginx hostnames becomes each node's own.
A name goes to the nodes that route it, an unrouted one to the nodes whose
nginx holds a route or a certificate (to every nginx node where none does),
the old file goes, and a second run changes nothing."""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))

_spec = importlib.util.spec_from_file_location(
    "m0061", os.path.join(os.path.dirname(HERE), "statemigrations", "0061_hostnames_are_a_nodes_own.py"))
m0061 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0061)


class Placed(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, True)

    def put(self, names, recs):
        (self.state / "nginx-hostnames.json").write_text(json.dumps(names), encoding="utf-8")
        if recs is not None:
            (self.state / "nginx.json").write_text(json.dumps(recs), encoding="utf-8")

    def hosts(self):
        return {nid: rec.get("hosts", []) for nid, rec in json.loads((self.state / "nginx.json").read_text()).items()}

    def test_a_name_goes_where_it_is_routed_and_a_spare_one_where_nginx_is_at_work(self):
        self.put(["www.example.com", "spare.example.com", "lan.example.net"],
                 {"vps": {"routes": [{"host": "www.example.com", "path": "/", "port": 80}, {"host": "*", "port": 81},
                                     {"host": "typed.example.com", "port": 82}]},
                  "lan": {"routes": [{"host": "lan.example.net", "port": 8080}]},
                  "new": {"image": {"tag": "1.29"}}})
        m0061.run({"state": str(self.state)})
        self.assertEqual(self.hosts(), {"vps": ["spare.example.com", "typed.example.com", "www.example.com"],
                                        "lan": ["lan.example.net", "spare.example.com"], "new": []},
                         "the node just made lists nothing of the others'")
        self.assertFalse((self.state / "nginx-hostnames.json").exists(), "the one list is gone")
        was = (self.state / "nginx.json").read_text()
        m0061.run({"state": str(self.state)})
        self.assertEqual((self.state / "nginx.json").read_text(), was, "a second run changes nothing")
        self.assertEqual(oct(os.stat(self.state / "nginx.json").st_mode & 0o777), "0o600")

    def test_where_no_nginx_is_at_work_every_one_takes_the_spare_names(self):
        self.put(["a.example.com"], {"one": {"image": {}}, "two": {"certs": {"x.org": {"set": False}}}})
        m0061.run({"state": str(self.state)})
        self.assertEqual(self.hosts(), {"one": ["a.example.com"], "two": ["a.example.com"]})

    def test_a_certificate_alone_is_nginx_at_work(self):
        self.put(["a.example.com"], {"one": {"image": {}}, "two": {"certs": {"example.com": {"set": True}}}})
        m0061.run({"state": str(self.state)})
        self.assertEqual(self.hosts(), {"one": [], "two": ["a.example.com"]})

    def test_no_file_no_record_and_a_damaged_list(self):
        m0061.run({"state": str(self.state)})
        self.assertEqual(list(self.state.iterdir()), [], "nothing to move, nothing made")
        self.put(["a.example.com"], None)
        m0061.run({"state": str(self.state)})
        self.assertEqual(list(self.state.iterdir()), [], "no nginx anywhere: the names go with the file")
        self.put({"not": "a list"}, {"one": {"routes": [{"host": "r.example.com", "port": 80}]}})
        m0061.run({"state": str(self.state)})
        self.assertEqual(self.hosts(), {"one": ["r.example.com"]}, "a routed name is on its node's list whatever the old file held")


if __name__ == "__main__":
    unittest.main()
