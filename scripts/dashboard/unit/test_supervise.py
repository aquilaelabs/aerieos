"""What the supervisor asks of the dashboard:
it found the server by 'dashboard/server.py' on any command line, which a
test harness's copy answers to as well, and wrote its saved-sessions file
with printf, so a folder's name with a quote in it spoiled the file. The
server leaves its pid beside its lock now, and scripts/lib/supervise.sh
reads it and escapes what it writes."""
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

LIB = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib", "supervise.sh"))
ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))


def sh(body, **env):
    p = subprocess.run(["bash", "-c", f". {LIB}\n{body}"], capture_output=True, text=True, check=False,
                       env={**os.environ, **env})
    return p.returncode, p.stdout


class Pid(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        os.makedirs(os.path.join(self.d, "dashboard"))
        self.server = os.path.join(self.d, "dashboard", "server.py")
        with open(self.server, "w") as f:
            f.write("import time\ntime.sleep(60)\n")

    def spawn(self, argv):
        p = subprocess.Popen(argv)
        self.addCleanup(lambda: (p.kill(), p.wait()))
        return p

    def left(self, text):
        with open(os.path.join(self.d, ".server.pid"), "w") as f:
            f.write(text)

    def test_the_pid_the_server_left_while_it_is_a_server(self):
        p = self.spawn([sys.executable, self.server])
        self.left(f"{p.pid}\n")
        self.assertEqual(sh(f"dashboard_pid {self.d}"), (0, f"{p.pid}\n"))
        # ...read from DASHBOARD_STATE where no folder is named.
        self.assertEqual(sh("dashboard_pid", DASHBOARD_STATE=self.d), (0, f"{p.pid}\n"))

    def test_not_a_pid_that_is_gone_or_is_something_else_now(self):
        gone = self.spawn([sys.executable, "-c", "pass"])
        gone.wait()
        self.left(f"{gone.pid}\n")
        self.assertEqual(sh(f"dashboard_pid {self.d}")[0], 1)
        other = self.spawn(["sleep", "60"])
        self.left(f"{other.pid}\n")
        self.assertEqual(sh(f"dashboard_pid {self.d}"), (1, ""), "the number went to another process: not the dashboard")
        for junk in ("", "soon\n", "12; rm -rf /\n"):
            self.left(junk)
            self.assertEqual(sh(f"dashboard_pid {self.d}"), (1, ""), junk)

    def test_a_copy_of_the_server_elsewhere_is_not_this_one(self):
        # The harness's copy runs beside the real one on a node: with a pid
        # left here, only that process answers.
        mine = self.spawn([sys.executable, self.server])
        elsewhere = self.spawn([sys.executable, self.server])
        self.left(f"{mine.pid}\n")
        self.assertEqual(sh(f"dashboard_pid {self.d}"), (0, f"{mine.pid}\n"))
        self.assertNotEqual(mine.pid, elsewhere.pid)


    def test_a_start_forgets_the_pid_of_a_server_that_is_gone(self):
        # The start after an update: the number is the old container's, and
        # the new server has not said its own yet.
        gone = self.spawn([sys.executable, "-c", "pass"])
        gone.wait()
        self.left(f"{gone.pid}\n")
        sh(f"dashboard_pid_forget {self.d}")
        self.assertFalse(os.path.exists(os.path.join(self.d, ".server.pid")), "found by its command line from here")
        # ...and never the pid of one that runs.
        p = self.spawn([sys.executable, self.server])
        self.left(f"{p.pid}\n")
        sh(f"dashboard_pid_forget {self.d}")
        self.assertEqual(sh(f"dashboard_pid {self.d}"), (0, f"{p.pid}\n"))

    def test_the_start_hook_forgets_it_before_it_starts_one(self):
        with open(os.path.join(ROOT, "scripts", "startup.d", "15-dashboard.sh"), encoding="utf-8") as f:
            src = f.read()
        self.assertLess(src.index("dashboard_pid_forget"), src.index("nohup env"))


class NoPidLeft(unittest.TestCase):
    """Where the server left no pid, it is found by its command line: python
    by any path, with any flags, running a dashboard/server.py."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        # A folder name of its own, so no other server on the machine answers.
        self.dash = os.path.join(self.d, "nopid-dashboard")
        os.makedirs(self.dash)
        self.server = os.path.join(self.dash, "server.py")
        with open(self.server, "w") as f:
            f.write("import time\ntime.sleep(60)\n")

    def found(self, argv):
        p = subprocess.Popen(argv)
        self.addCleanup(lambda: (p.kill(), p.wait()))
        body = "dashboard_pid() { " + _fallback().replace("dashboard/server", "nopid-dashboard/server") + "; }; dashboard_pid"
        out = subprocess.run(["bash", "-c", body], capture_output=True, text=True, check=False).stdout.split()
        return str(p.pid) in out

    def test_a_server_started_by_the_interpreters_full_path_or_with_flags(self):
        self.assertTrue(self.found([sys.executable, self.server]), "the way a server starts itself again")
        self.assertTrue(self.found([sys.executable, "-u", self.server]))
        self.assertTrue(self.found(["python3", "-u", self.server]))

    def test_a_command_that_only_names_the_file_is_not_the_server(self):
        self.assertFalse(self.found(["bash", "-c", f"sleep 60; : python3 {self.server}"]))
        self.assertFalse(self.found(["sleep", "60", self.server]))


def _fallback():
    """The pgrep the function runs where no pid file is, without its head."""
    with open(LIB, encoding="utf-8") as f:
        src = f.read()
    import re
    m = re.search(r"pid=\"\$\((pgrep -f '[^']+' 2>/dev/null)", src)
    assert m, "supervise.sh looks for the server by its command line where no pid was left"
    return m.group(1)


class OneDefinition(unittest.TestCase):
    def test_the_command_asks_the_supervisors_function(self):
        with open(os.path.join(ROOT, "scripts", "aerie"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn('. "$AERIE_SCRIPTS/lib/supervise.sh"', src)
        self.assertNotIn("\ndashboard_pid() {", src, "aerie carries no second definition")

    def test_the_command_reads_the_servers_folder_off_any_command_line(self):
        with open(os.path.join(ROOT, "scripts", "aerie"), encoding="utf-8") as f:
            src = f.read()
        fn = src[src.index("\ndashboard_dir() {"):]
        fn = fn[:fn.index("\n}\n") + 3]
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, "dashboard"))
        server = os.path.join(d, "dashboard", "server.py")
        with open(server, "w") as f:
            f.write("import time\ntime.sleep(60)\n")
        for argv in ([sys.executable, server], ["python3", "-u", server]):
            p = subprocess.Popen(argv)
            self.addCleanup(lambda p=p: (p.kill(), p.wait()))
            with open(os.path.join(d, ".server.pid"), "w") as f:
                f.write(f"{p.pid}\n")
            rc, out = sh(f"{fn}\ndashboard_dir", DASHBOARD_STATE=d)
            self.assertEqual((rc, out), (0, os.path.join(d, "dashboard") + "\n"), argv)

    def test_a_server_that_starts_itself_again_keeps_its_own_command_line(self):
        """Its flags with it: started again without -u its log was held back
        in a buffer."""
        with open(os.path.join(ROOT, "scripts", "dashboard", "server.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("[sys.executable, *sys.argv]", src)
        self.assertIn("os.execv(sys.executable, sys.orig_argv)", src)


class Json(unittest.TestCase):
    def test_a_folders_name_cannot_spoil_the_file(self):
        for name in ('/work/plain', '/work/my "quoted" app', "/work/back\\slash", "/work/tab\there", "/work/bell\x07"):
            rc, out = sh('printf \'{"cwd": "%s"}\' "$(json_str "$1")"'.replace("$1", "$NAME"), NAME=name)
            self.assertEqual(rc, 0)
            want = "".join(c for c in name if c >= " " or c == "\t")
            self.assertEqual(json.loads(out)["cwd"], want, name)


class StopAfterARestart(unittest.TestCase):
    """The supervisor starts a dead dashboard again through its hook, which
    leaves the server running behind it. Started through a pipe, the server
    kept the pipe open, the line never ended, and a TERM was not heard."""

    LOOP = """
trap 'echo stopped; exit 0' TERM
restarted=0
while :; do
    sleep 0.2 &
    wait $! 2>/dev/null || true
    if [ "$restarted" = 0 ]; then
        restarted=1
        echo restarting
        %s
    fi
done
"""
    HOOK = "sleep 30 &"          # what the hook leaves behind, holding its output

    def run_loop(self, line):
        import signal
        import tempfile
        import time
        with tempfile.TemporaryDirectory() as d:
            hook = os.path.join(d, "hook.sh")
            with open(hook, "w") as f:
                f.write("#!/bin/bash\n" + self.HOOK + "\n")
            p = subprocess.Popen(["bash", "-c", self.LOOP % line.replace("HOOK", hook)], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True, start_new_session=True)
            try:
                time.sleep(1.0)
                p.send_signal(signal.SIGTERM)
                try:
                    p.wait(timeout=3)
                    return True
                except subprocess.TimeoutExpired:
                    return False
            finally:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(p.pid, signal.SIGKILL)
                p.wait()

    def test_a_stop_is_heard_after_the_dashboard_was_started_again(self):
        src = open(os.path.join(ROOT, "scripts", "supervisor.sh"), encoding="utf-8").read()
        new = "bash /opt/aerieos/scripts/startup.d/15-dashboard.sh 2>&1 &\n            wait $! 2>/dev/null || true"
        self.assertIn(new, src)
        self.assertNotIn("15-dashboard.sh 2>&1 | sed", src)
        # The shape it has now hears the stop; the one it had did not.
        self.assertTrue(self.run_loop("bash HOOK 2>&1 &\n        wait $! 2>/dev/null || true"))
        self.assertFalse(self.run_loop("bash HOOK 2>&1 | sed 's/^/[dashboard] /' || true"),
                         "through a pipe the line waits on what the hook left running")


if __name__ == "__main__":
    unittest.main()
