"""The keys the dashboard's terminal sends down its socket (lib/tmux-keys.conf,
page-term.js TERM_LEAVE, TERM_LINE_UP, TERM_LINE_DOWN), through a real tmux
client: a line of history up enters copy mode and a line down ends it at
the bottom, a drag's lines arriving at once all counted (assume-paste-time);
the leave key, ahead of what is typed, takes a pane out of copy mode so the
first letter reaches the program; and on a pane not in a mode none of
them is ever typed. And a mouse in a coding agent's pane, as the terminal
reports one: a drag let go copies and leaves a pane that was scrolled back
where it was, a click there is no key, and what a program puts on the
clipboard itself is sent on."""
import base64
import fcntl
import os
import pty
import re
import select
import shutil
import struct
import subprocess
import tempfile
import termios
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CONF = os.path.join(HERE, "..", "..", "lib", "tmux-keys.conf")
BBTTY = os.path.join(HERE, "..", "bb-tty")
PAGE = os.path.join(HERE, "..", "page-term.js")
HANDS = os.path.join(HERE, "..", "page-termclip.js")


@unittest.skipUnless(shutil.which("tmux"), "no tmux here")
class Leave(unittest.TestCase):
    def setUp(self):
        self.sock = os.path.join(tempfile.mkdtemp(), "s")
        self.tm("-f", CONF, "new-session", "-d", "-x", "80", "-y", "10", "-s", "t", "seq 1 100; cat")
        self.addCleanup(self.tm, "kill-server")
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.environ["TERM"] = "xterm-256color"
            os.execvp("tmux", ["tmux", "-S", self.sock, "attach", "-t", "t"])
        self.addCleanup(lambda: os.close(self.fd))
        self.wait(lambda: self.tm("list-clients", "-F", "x").strip())

    def tm(self, *a):
        return subprocess.run(["tmux", "-S", self.sock, *a], capture_output=True, text=True, timeout=10).stdout

    def wait(self, ok, s=5):
        end = time.time() + s
        while time.time() < end and not ok():
            time.sleep(0.05)
        return ok()

    def mode(self):
        return self.tm("display-message", "-p", "-t", "t", "#{pane_in_mode}").strip()

    def screen(self):
        return [ln for ln in self.tm("capture-pane", "-p", "-t", "t").split("\n") if ln]

    def test_the_page_sends_the_keys_tmux_keys_conf_binds(self):
        page = open(PAGE, encoding="utf-8").read() + open(HANDS, encoding="utf-8").read()
        for name, n in (("TERM_LEAVE", "9001"), ("TERM_LINE_UP", "9002"), ("TERM_LINE_DOWN", "9003")):
            self.assertIn(f'{name} = "\\x1b[{n}~"', page)
        self.assertIn('user-keys[0] "\\e[9001~"', open(CONF, encoding="utf-8").read())
        # ...and bb-tty gives it to the server before every attach.
        text = open(BBTTY, encoding="utf-8").read()
        self.assertEqual(text.count("exec tmux attach-session"), text.count("tmux_keys\n"))

    def test_in_copy_mode_it_leaves_and_what_follows_is_the_programs(self):
        self.tm("copy-mode", "-t", "t")
        self.assertEqual(self.mode(), "1")
        os.write(self.fd, b"\x1b[9001~hello\r")
        self.assertTrue(self.wait(lambda: "hello" in self.screen()), self.screen())
        self.assertEqual(self.mode(), "0")

    def test_out_of_copy_mode_none_is_ever_typed(self):
        os.write(self.fd, b"\x1b[9001~\x1b[9003~\x1b[9003~world\r")
        self.assertTrue(self.wait(lambda: "world" in self.screen()), self.screen())
        self.assertNotIn("900", "".join(self.screen()))

    def pos(self):
        return self.tm("display-message", "-p", "-t", "t", "#{pane_in_mode} #{scroll_position}").strip()

    def test_a_drags_lines_at_once_all_count(self):
        self.wait(lambda: "100" in self.screen())
        os.write(self.fd, b"\x1b[9002~" * 9)
        self.assertTrue(self.wait(lambda: self.pos() == "1 9"), self.pos())
        os.write(self.fd, b"\x1b[9003~" * 4)
        self.assertTrue(self.wait(lambda: self.pos() == "1 5"), self.pos())
        # Past the bottom: copy mode ends by itself, and the rest are nothing.
        os.write(self.fd, b"\x1b[9003~" * 12 + b"\x1b[9001~hi\r")
        self.assertTrue(self.wait(lambda: "hi" in self.screen()), self.screen())
        self.assertEqual(self.mode(), "0")
        self.assertNotIn("900", "".join(self.screen()))

    def test_a_page_up_in_an_agents_pane_is_the_keyboards_own(self):
        # What the page sends where the terminal takes the mouse: a page of
        # tmux's history, or the program's own key where it has the screen.
        self.tm("source-file", os.path.join(os.path.dirname(CONF), "tmux.conf"), ";", "source-file", CONF)
        self.wait(lambda: "100" in self.screen())
        os.write(self.fd, b"\x1b[5~")
        self.assertTrue(self.wait(lambda: self.pos().startswith("1 ") and self.pos() != "1 0"), self.pos())
        os.write(self.fd, b"\x1b[6~\x1b[6~")
        self.assertTrue(self.wait(lambda: self.mode() == "0"), "the bottom ends copy mode")
        self.tm("respawn-pane", "-k", "-t", "t", "printf '\\033[?1049h'; exec cat -v")
        self.wait(lambda: self.tm("display-message", "-p", "-t", "t", "#{alternate_on}").strip() == "1")
        os.write(self.fd, b"\x1b[5~\x1b[6~\r")
        self.assertTrue(self.wait(lambda: "^[[5~^[[6~" in "".join(self.screen())), self.screen())
        self.assertEqual(self.mode(), "0")


@unittest.skipUnless(shutil.which("tmux"), "no tmux here")
class Mouse(unittest.TestCase):
    """A pane with tmux's mouse on, whose program takes no mouse of its own."""
    CLIP = re.compile(rb"\x1b\]52;[^;]*;([^\x07\x1b]*)")

    def setUp(self):
        self.sock = os.path.join(tempfile.mkdtemp(), "s")
        self.tm("-f", CONF, "new-session", "-d", "-x", "80", "-y", "20", "-s", "t", "seq 1 100; exec cat")
        self.addCleanup(self.tm, "kill-server")
        self.tm("set-option", "-t", "t", "mouse", "on")
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.environ["TERM"] = "xterm-256color"
            os.execvp("tmux", ["tmux", "-S", self.sock, "attach", "-t", "t"])
        self.addCleanup(lambda: os.close(self.fd))
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", 20, 80, 0, 0))
        end = time.time() + 5
        while time.time() < end and "100" not in self.tm("capture-pane", "-p", "-t", "t"):
            self.read(0.1)
        self.read(0.4)

    def tm(self, *a):
        return subprocess.run(["tmux", "-S", self.sock, *a], capture_output=True, text=True, timeout=10, check=False).stdout

    def read(self, s=0.5):
        got, end = b"", time.time() + s
        while time.time() < end:
            if select.select([self.fd], [], [], 0.05)[0]:
                got += os.read(self.fd, 65536)
        return got

    def at(self):
        return self.tm("display-message", "-p", "-t", "t", "#{pane_in_mode} #{scroll_position} #{selection_present}").strip()

    def drag(self):
        """Pressed at a line's first column, dragged two lines down, let go."""
        for b in (b"\x1b[<0;1;3M", b"\x1b[<32;2;4M", b"\x1b[<32;3;5M"):
            os.write(self.fd, b)
            self.read(0.1)
        os.write(self.fd, b"\x1b[<0;3;5m")
        return [base64.b64decode(x).decode() for x in self.CLIP.findall(self.read(0.8))]

    def scroll(self):
        os.write(self.fd, b"\x1b[<64;5;5M" * 4)
        self.read()
        self.assertRegex(self.at(), r"^1 [1-9]\d* 0$")
        return self.at().split()[1]

    def test_a_drag_let_go_copies_and_leaves_the_history_where_it_was(self):
        was = self.scroll()
        self.assertEqual(self.drag(), ["70\n71\n72"])
        self.assertEqual(self.at(), f"1 {was} 1", "scrolled where it was, the text still marked")

    def test_a_click_in_the_history_takes_the_mark_off_and_is_no_key(self):
        was = self.scroll()
        self.drag()
        for button in (b"0", b"2"):
            os.write(self.fd, b"\x1b[<" + button + b";9;9M\x1b[<" + button + b";9;9m")
            self.read()
            self.assertEqual(self.at(), f"1 {was} 0")

    def test_at_the_newest_line_a_drag_copies_and_copy_mode_ends(self):
        self.assertEqual(len(self.drag()), 1)
        self.assertEqual(self.at().split()[0], "0", "so what the program prints next is seen")

    def test_what_a_program_puts_on_the_clipboard_is_sent_on(self):
        self.tm("respawn-pane", "-k", "-t", "t", "printf '\\033]52;c;aGVsbG8=\\007'; exec cat")
        self.assertEqual([base64.b64decode(x) for x in self.CLIP.findall(self.read(1))], [b"hello"])

    def test_a_line_of_scroll_in_a_full_screen_program_is_its_own_arrow(self):
        self.tm("respawn-pane", "-k", "-t", "t", "printf '\\033[?1049h'; exec cat -v")
        self.read(0.6)
        os.write(self.fd, b"\x1b[9002~\x1b[9003~\r")
        self.read(0.6)
        self.assertEqual(self.at().split()[0], "0")
        self.assertIn("^[[A^[[B", self.tm("capture-pane", "-p", "-t", "t").replace("O", "["))


if __name__ == "__main__":
    unittest.main()
