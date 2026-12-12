"""`aerie toolchains check` asks its rows several at once and prints them in
the order asked, the android rows one after another in a lane of their own."""
import os
import re
import subprocess
import time
import unittest

SDK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib", "sdk.sh")


def run(names, body, env=None):
    with open(SDK, encoding="utf-8") as f:
        src = f.read()
    fn = re.search(r"^sdk_check\(\) \{\n.*?^\}\n", src, re.S | re.M).group(0)
    script = f"sdk_checkable() {{ echo; }}\nsdk_check_one() {{\n{body}\n}}\n{fn}\nsdk_check {names}\n"
    began = time.monotonic()
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60,
                       env=dict(os.environ, **(env or {})), check=False)
    return r.stdout.split(), time.monotonic() - began


class AtOnce(unittest.TestCase):
    def test_rows_come_in_the_order_asked_whichever_answers_first(self):
        out, _ = run("a b android:x c android:y d",
                     'case "$1" in a) sleep 0.4;; b) sleep 0.2;; esac; echo "$1"')
        self.assertEqual(out, ["a", "b", "android:x", "c", "android:y", "d"])

    def test_the_waits_overlap(self):
        out, took = run("a b c d e f", 'sleep 0.5; echo "$1"')
        self.assertEqual(len(out), 6)
        self.assertLess(took, 2.0, "six half-second rows one after another take three seconds")

    def test_the_android_rows_are_never_asked_together(self):
        out, _ = run("android:a android:b android:c",
                     '[ ! -e "$LOCK" ] || echo "together"; : > "$LOCK"; sleep 0.1; rm -f "$LOCK"; echo "$1"',
                     env={"LOCK": f"/tmp/bb-check-test-{os.getpid()}"})
        self.assertEqual(out, ["android:a", "android:b", "android:c"])

    def test_a_row_whose_probe_fails_still_leaves_the_rest(self):
        out, _ = run("a b c", '[ "$1" != b ] || return 1; echo "$1"')
        self.assertEqual(out, ["a", "c"])

    def test_more_rows_than_go_at_once_all_answer(self):
        out, _ = run(" ".join(f"r{i}" for i in range(20)), 'echo "$1"', env={"SDK_CHECK_AT_ONCE": "3"})
        self.assertEqual(out, [f"r{i}" for i in range(20)])


if __name__ == "__main__":
    unittest.main()
