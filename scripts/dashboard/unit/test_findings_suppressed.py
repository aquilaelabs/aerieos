"""findings.py: a SARIF result the code itself suppressed is not a finding.
Semgrep keeps a `# nosemgrep:` line in its SARIF with a `suppressions`
entry rather than dropping it, and every line annotated on 2 Oct still
showed on the Static analysis tab (4 Oct)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import findings  # noqa: E402


def run(*results):
    return {"tool": {"driver": {"name": "semgrep", "rules": [{"id": "r1"}]}}, "results": list(results)}


def res(line, **extra):
    return dict({"ruleId": "r1", "message": {"text": "m"},
                 "locations": [{"physicalLocation": {"artifactLocation": {"uri": "/src/app/x.py"},
                                                     "region": {"startLine": line}}}]}, **extra)


class Suppressed(unittest.TestCase):
    def rows(self, *results):
        out = findings._parse_run(run(*results), {"app"})
        return out[1] if isinstance(out, tuple) else out

    def test_an_in_source_suppression_is_dropped_and_a_rejected_one_kept(self):
        rows = self.rows(res(1), res(2, suppressions=[{"kind": "inSource"}]),
                         res(3, suppressions=[{"kind": "inSource", "status": "rejected"}]))
        lines = sorted(r.get("line") for r in rows)
        self.assertEqual(lines, [1, 3])

    def test_a_line_is_a_whole_number_and_a_link_is_http_or_https(self):
        rows = self.rows(res("<img src=x>"), res("12"), res(None), res(-4))
        self.assertEqual(sorted(r["line"] for r in rows), [0, 0, 0, 12])
        self.assertEqual([findings._link(u) for u in ("https://example.com/r1", "HTTP://example.com", "javascript:alert(1)",
                                                       "data:text/html,x", " https://example.com", None, 7)],
                         ["https://example.com/r1", "HTTP://example.com", "", "", "", "", ""])
        hostile = {"tool": {"driver": {"name": "semgrep", "rules": [{"id": "r1", "helpUri": "javascript:alert(1)"}]}}, "results": [res(1)]}
        out = findings._parse_run(hostile, {"app"})
        self.assertEqual([r["uri"] for r in (out[1] if isinstance(out, tuple) else out)], [""])


if __name__ == "__main__":
    unittest.main()
