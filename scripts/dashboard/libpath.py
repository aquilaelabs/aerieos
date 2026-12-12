"""The command's library (scripts/lib) on the import path, for server.py,
whose top level holds imports and no statement with an effect: `import
libpath` and then the module it wants. A module a test may load by its file
alone puts the folder on the path in a line of its own instead, since this
file is found only beside a module imported by name.

It goes after this folder's own modules and never before: the two folders
each hold a diag.py, and the dashboard's must be the one it finds.
"""
import os
import sys

LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
if LIB not in sys.path:
    sys.path.append(LIB)
