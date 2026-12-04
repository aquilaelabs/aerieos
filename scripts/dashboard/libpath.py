"""The command's library (scripts/lib) on the import path, for a module of
the dashboard that reads one of its files: `import libpath` and then the
module it wants (product, repofiles, bundleparts).

It goes after this folder's own modules and never before: the two folders
each hold a diag.py, and the dashboard's must be the one it finds.
"""
import os
import sys

LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
if LIB not in sys.path:
    sys.path.append(LIB)
