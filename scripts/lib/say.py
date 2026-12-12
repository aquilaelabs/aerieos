"""How a helper behind `aerie` ends on an error: the one line every verb
prints, and the check of an answer for one.

The line is the product's own word in brackets (product.said, from the one
table of names), ` ERROR: ` and the sentence, on stderr, and the exit code
is 1. The dashboard reads that prefix out of a relayed verb's output and
the suites assert it, so the bytes are written in one place: SAY here is
what every helper's own line starts with.

Standard library only, and no network module among it: a helper that never
reaches the controller says what went wrong without loading http or ssl.
"""
import sys
from typing import NoReturn

import product

# The head of every line a helper says of its own: "[word]".
SAY = product.said


# How a verb ends, by its exit code, so a script tells the outcomes apart
# without reading the words (aerie help says them):
#   0    done
#   1    failed or refused: the sentence says which, and why
#   10   held: asked, and it waits for a person; nothing has changed yet
#   11   denied: a person answered no
#   12   unanswered: asked, and nobody answered in the time the verb waits
EXIT_HELD, EXIT_DENIED, EXIT_UNANSWERED = 10, 11, 12


def held(line="") -> NoReturn:
    """A verb whose ask waits for a person ends here: its line on stdout,
    then the exit code for held. It never returns."""
    if line:
        print(line)
    sys.stdout.flush()
    sys.exit(EXIT_HELD)


def ended(prefixed, code) -> NoReturn:
    """A verb that waited on a person ends: the line, already prefixed, on
    stderr, and the exit code of how it ended. It never returns."""
    sys.stderr.write(prefixed + "\n")
    sys.exit(code)


def die(msg) -> NoReturn:
    """The error line for msg on stderr, then exit code 1. It never returns."""
    sys.stderr.write(f"{SAY} ERROR: {msg}\n")
    sys.exit(1)


def need(answer):
    """An answer from the controller's API or a dashboard module, handed
    back when it is good. A dict with a truthy "error" ends the helper on
    that error."""
    if isinstance(answer, dict) and answer.get("error"):
        die(answer["error"])
    return answer
