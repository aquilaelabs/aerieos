"""Which commands a shell line runs, and whether one of them is refused.

A house rule can refuse commands outright (rules.py, `refuse`), and the
PreToolUse guard on a session's Bash calls (bb-rule-hook) asks this whether
the line about to run starts one. Here, in scripts/lib, because the guard
runs on a node, which carries this directory and not the dashboard's
modules, and rules.py reads it from the controller side the same way.

The line is read as a shell would split it, not as text: a word inside
quotes is an argument, so `grep "apt install" notes.md` runs grep and is
let through, while `sudo apt install jq` runs apt and is not. Each simple
command is cut at `;`, `&&`, `||`, `|`, `&`, a newline and the brackets of
`$(...)`, a backtick and a subshell; a redirection is not one of a
command's words, wherever it stands; a `#` starts a comment only where it
starts a word; the wrappers that run another command in front of
it (sudo, env, timeout, nohup, `aerie run --` and the like) and leading
VAR=value assignments are stepped over; `bash -c '...'` is read again
inside; a heredoc's body is data and is not read at all.

A pattern is the start of a command, as typed: `apt install` refuses
`apt install jq` and `apt install`, not `apt list`; a shell glob in it
matches the way fnmatch does, so `pkill -f *` is the same as `pkill -f`.
The first word is also tried as its basename, so `emulator -avd` refuses
`$ANDROID_HOME/emulator/emulator -avd x` as well.

What this cannot see is said rather than pretended: a command built from a
variable or a script written to a file and run is not read. The guard is
the cheap half (a mistake made by habit is stopped with the reason); the
rule's text in the session's prompt is still the whole of the instruction.
"""
import fnmatch
import os
import re
import shlex

SEPARATORS = {";", ";;", "&&", "||", "|", "|&", "&", "(", ")", "\n"}
# What runs the next word as the command. Each maps to how many of its own
# arguments to skip, counted after its options; options are skipped as long
# as they start with a dash.
WRAPPERS = {"sudo": 0, "doas": 0, "env": 0, "command": 0, "exec": 0, "nohup": 0,
            "time": 0, "nice": 0, "ionice": 0, "stdbuf": 0, "setsid": 0, "xargs": 0,
            "timeout": 1, "chronic": 0}
# Options of a wrapper that take a value, so the value is not read as the
# command: `sudo -u bob apt install`, `timeout -s KILL 30 cmd`.
_VALUED = {"sudo": {"-u", "-g", "-h", "-p", "-C", "-D", "-r", "-t", "-U"},
           "doas": {"-u", "-C"},
           "timeout": {"-s", "-k", "--signal", "--kill-after"},
           "nice": {"-n"}, "ionice": {"-c", "-n"}, "env": {"-u", "-C", "-S"},
           "xargs": {"-I", "-n", "-P", "-d", "-L", "-s", "-E", "-a"}}
_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
# The shell's own words in front of a command: `until ! pgrep -f x` runs
# pgrep (a wait loop that way was the shape the refusal missed).
KEYWORDS = {"!", "if", "then", "else", "elif", "while", "until", "do", "{", "}"}
# The words that start a loop's test or its body: what a wait loop runs.
LOOP_WORDS = {"while", "until", "do"}
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
MAX_DEPTH = 3


# A redirection's operator, and the two marks the reader puts around a whole
# redirection (its descriptor, operator and target) so the words inside are
# told from the command's own.
_REDIR = re.compile(r"&>>|&>|>>|>&|>\||<<<|<<-|<<|<&|<>|>|<")
_OPEN, _CLOSE = "\x00", "\x01"
_BREAKS = set(" \t\r\n;&|()<>")


def _plain(text):
    """The line as its commands alone, read once from the left with the
    shell's quoting in hand. A heredoc's body is removed (what follows
    `<<WORD` up to the line that is WORD is data a command reads, never a
    command); a comment is removed, and only where a `#` starts a word, so
    `$#` and `a#b` keep the rest of their line; a backtick outside quotes
    is read as the `$(` or `)` it stands for; and each redirection
    is set between two marks with its operator said plainly, so `2>&1` is
    one redirection and never a `&` that ends the command."""
    text = text.replace(_OPEN, " ").replace(_CLOSE, " ")
    out, ending, quote, word, tick = [], [], "", False, False
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if quote:
            out.append(c)
            if c == "\\" and quote == '"' and i + 1 < n:
                out.append(text[i + 1])
                i += 1
            elif c == quote:
                quote = ""
            i += 1
            continue
        if c == "\\" and i + 1 < n:
            out += [c, text[i + 1]]
            word = text[i + 1] != "\n"
            i += 2
            continue
        if c in "'\"":
            quote, word = c, True
            out.append(c)
            i += 1
            continue
        if c == "\n" and ending:
            j = i + 1
            while ending and j <= n:
                k = text.find("\n", j)
                k = n if k < 0 else k
                if text[j:k].strip() == ending[0]:
                    ending.pop(0)
                j = k + 1
            ending = []
            out.append("\n")
            word = False
            i = j
            continue
        if c == "#" and not word:
            k = text.find("\n", i)
            i = n if k < 0 else k
            continue
        if c == "`":
            # Read as the `$(...)` it is the old spelling of.
            out.append(" ) " if tick else " $ ( ")
            tick = not tick
            word = False
            i += 1
            continue
        if (c in "<>" and text[i + 1:i + 2] != "(") or (c == "&" and text[i + 1:i + 2] == ">"):
            # The descriptor in front (`2>`), when the digits are a word of
            # their own, is the redirection's and not an argument.
            k = len(out)
            while k and out[k - 1].isdigit():
                k -= 1
            fd = ""
            if k < len(out) and (k == 0 or out[k - 1][-1] in _BREAKS):
                fd = "".join(out[k:])
                del out[k:]
            here = _HEREDOC.match(text, i)
            if here:
                ending.append(here.group(2))
                out.append(f" {_OPEN} {fd}<< {here.group(2)} {_CLOSE} ")
                word = False
                i = here.end()
                continue
            op = _REDIR.match(text, i).group()
            j = i + len(op)
            while j < n and text[j] in " \t":
                j += 1
            k, q = j, ""
            while k < n:
                d = text[k]
                if q:
                    if d == "\\" and q == '"':
                        k += 1
                    elif d == q:
                        q = ""
                elif d == "\\":
                    k += 1
                elif d in "'\"":
                    q = d
                elif d in _BREAKS or d == "`":
                    break
                k += 1
            k = min(k, n)
            said = op.replace("&", "").replace("|", "").replace("-", "")
            out.append(f" {_OPEN} {fd}{said} {text[j:k]} {_CLOSE} ")
            word = False
            i = k
            continue
        out.append(c)
        word = c not in _BREAKS
        i += 1
    return "".join(out)


def _tokens(text):
    lex = shlex.shlex(text, posix=True, punctuation_chars=";&|()")
    lex.whitespace = " \t\r"          # a newline is a separator, said below
    lex.wordchars += "~-./*?[]{}=:,+%@^!$#"
    lex.commenters = ""               # _plain has taken the comments out
    try:
        return list(lex)
    except ValueError:
        # An unbalanced quote: read the words it does have, plainly. A
        # guard that cannot parse a line lets it through rather than guess.
        return text.replace("\n", " ; ").split()


def _unwrap(words):
    """The words of the command a wrapper runs, with the wrapper, its
    options and any VAR=value in front stepped over."""
    i = 0
    while i < len(words):
        w = words[i]
        if _ASSIGN.match(w) or w in KEYWORDS:
            i += 1
            continue
        if w == "aerie" and words[i + 1:i + 2] == ["run"]:
            # `aerie run [--node N] -- CMD`: the command is after the `--`.
            try:
                i = words.index("--", i) + 1
            except ValueError:
                return words[i:]
            continue
        base = os.path.basename(w)
        # `bash scripts/aerie tests run` runs the script: read it as the
        # command, the way `bash -c '...'` is read again below.
        if base in ("bash", "sh", "dash", "zsh") and i + 1 < len(words) and not words[i + 1].startswith("-"):
            i += 1
            break
        if base in WRAPPERS:
            i += 1
            valued = _VALUED.get(base, set())
            while i < len(words) and words[i].startswith("-") and words[i] != "--":
                i += 2 if words[i] in valued else 1
            if i < len(words) and words[i] == "--":
                i += 1
            i += WRAPPERS[base]
            continue
        break
    return words[i:]


def _read(text, depth=0, both=False):
    """Every simple command the line runs, each as its list of words with
    its redirections left out. With `both`, a command that has
    redirections is also given with them in, as a second reading."""
    toks = _tokens(_plain(str(text or "")).replace("\\\n", " ").replace("\n", " \n "))
    out, cur, whole, inside = [], [], [], False
    # Whether the command being read opens a substitution (`kill $(pgrep
    # ...`), and the pipeline it ends, so a rule can refuse what a
    # command's output is fed to and leave the command alone be. Those
    # readings are a rule's (`both`), never a list of what the line runs.
    opens, piped, dollar = False, [], False
    for t in toks + [";"]:
        if t in (_OPEN, _CLOSE):
            inside = t == _OPEN
            continue
        # Punctuation run together (`);` after a `$(seq 1 9)`) is still
        # separators: read as a word, it hid the next command.
        if t in SEPARATORS or t.strip() == "" or (set(t) <= set(";&|()") and t):
            words = _unwrap(cur) if cur else []
            sub = bool(cur) and cur[-1] == "$"
            if sub:
                cur = cur[:-1]
                words = _unwrap(cur) if cur else []
            if words:
                out.append(words)
                # A loop's own command is also read with its loop word in
                # front (`until grep -q exited f`), so a rule can refuse
                # the wait loop and leave the plain command be.
                if cur[0] in LOOP_WORDS and words[0] != cur[0]:
                    out.append([cur[0]] + words)
                # ...and one whose output a substitution hands to another
                # with `$(` in front.
                if opens and both:
                    out.append(["$("] + words)
                # A pipeline is also read whole, its commands joined by `|`.
                if t == "|":
                    piped += words + ["|"]
                elif piped and both:
                    out.append(piped + words)
                # `bash -c 'apt install jq'` runs what is in the quotes.
                if (depth < MAX_DEPTH and os.path.basename(words[0]) in ("bash", "sh", "zsh", "dash")
                        and "-c" in words[1:]):
                    j = words.index("-c", 1)
                    if j + 1 < len(words):
                        out += _read(words[j + 1], depth + 1, both)
            if both and whole != cur:
                more = _unwrap(whole)
                if more and more != words:
                    out.append(more)
            if t != "|" and not (sub and not words):
                piped = []
            opens = (sub or dollar) and t.startswith("(")
            cur, whole, inside, dollar = [], [], False, False
            continue
        dollar = t.endswith("$")
        if dollar and len(t) > 1:
            t = t[:-1]                # `x=$(` leaves `x=$` before the bracket
        whole.append(t)
        if not inside:
            cur.append(t)
    return out


def commands(text, depth=0):
    """Every simple command the line runs, each as its list of words. A
    redirection is not one of a command's words: `2>/dev/null pkill -f x`
    runs pkill."""
    return _read(text, depth)


def _fits(words, pattern):
    said = " ".join(words)
    pat = " ".join(str(pattern).split())
    if not pat:
        return False
    # The pattern's first word names the program: it has to fit the command's
    # first word on its own, so a star there cannot cross into the arguments
    # (`*/test/run.sh` once refused `sed -n 1,5p scripts/.../test/run.sh`).
    head = pat.split(" ", 1)[0]
    base = os.path.basename(words[0])
    if not (fnmatch.fnmatchcase(words[0], head) or fnmatch.fnmatchcase(base, head)):
        return False
    if fnmatch.fnmatchcase(said, pat) or fnmatch.fnmatchcase(said, pat + " *"):
        return True
    if base != words[0]:
        said = " ".join([base] + words[1:])
        return fnmatch.fnmatchcase(said, pat) or fnmatch.fnmatchcase(said, pat + " *")
    return False


def first_match(text, patterns):
    """(the command as it was read, the pattern) for the first command in
    the line that a pattern refuses, or None. A pattern that starts with
    `!` is an exception: a command it fits is let through whatever else
    fits it (`!apt-get install* -s*`, a dry run)."""
    pats = [str(p).strip() for p in (patterns or []) if str(p).strip()]
    but = [p[1:].strip() for p in pats if p.startswith("!")]
    pats = [p for p in pats if not p.startswith("!")]
    if not pats:
        return None
    # A command with redirections is tried without them and with them, so
    # a pattern that names a redirection still fits.
    for words in _read(text, both=True):
        if any(_fits(words, b) for b in but):
            continue
        for p in pats:
            if _fits(words, p):
                return " ".join(words), p
    return None
