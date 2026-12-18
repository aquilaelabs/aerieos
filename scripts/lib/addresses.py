"""Where an install asks the project for what it keeps outside itself: its
releases, a release's files, what attests to one, and the vetted catalog.

Each is asked at the project's own site first, which sends the ask on to
where the thing lives today, and at that place by its own name when the
site does not answer. So where the code, the releases or the catalog are
kept can change without cutting any install off (the site's answer moves),
and the site being down cuts nobody off either (the second address is in
the install). Nothing is trusted for the address it came from: a release is
held to its signature and the catalog's index to its own, whichever
answered.

The site's addresses are for good: they are in every install. This file is
the one list of them; what cannot import it (the node agent, the stick
maker, the installer's shell) carries the same words, held to these by
scripts/dashboard/unit/test_addresses.py. Stdlib only.
"""
import urllib.error
import urllib.request

SITE = "https://aerieos.org/cgi-bin/at"
CODE = "https://github.com/aquilaelabs/aerieos"
API = "https://api.github.com/repos/aquilaelabs/aerieos"
CATALOG_AT = "https://raw.githubusercontent.com/aquilaelabs/aerieos-catalog"
# The catalog's repository, the address its own entries name (each a folder
# of it): a coding agent of AerieOS's own is the folder packs/agents/NAME.
CATALOG_REPO = "https://github.com/aquilaelabs/aerieos-catalog"
CATALOG_AGENTS = "packs/agents/"

# The releases, newest first: a page of a hundred either way.
RELEASES = (f"{SITE}/releases", f"{API}/releases?per_page=100")
# The newest stable release alone, for an ask that found none in its page:
# more than a page of pre-releases can come after one.
RELEASE_LATEST = (f"{SITE}/releases/latest", f"{API}/releases/latest")
# A release's files: under these, TAG/FILE.
RELEASE_FILES = (f"{SITE}/release", f"{CODE}/releases/download")
# What attests to a file, by its sha256: under these, sha256:HEX.
ATTESTATIONS = (f"{SITE}/attestation", f"{API}/attestations")
# The catalog's index and its signature, and its freshness statement: each
# a base that ends in a slash, the file's name after it.
CATALOG = (f"{SITE}/catalog/", f"{CATALOG_AT}/main/")
CATALOG_FRESH = (f"{SITE}/catalog-fresh/", f"{CATALOG_AT}/fresh/")

# How long the site is waited for before the second address is asked: it
# only sends an ask on, so a slow answer is no answer.
SITE_WAIT_S = 10


def release_file(tag, name):
    """The two addresses of one file of the release `tag`."""
    return tuple(f"{base}/{tag}/{name}" for base in RELEASE_FILES)


def attestation(digest):
    """The two addresses of what attests to the file whose sha256 is `digest` (hex)."""
    return tuple(f"{base}/sha256:{digest}" for base in ATTESTATIONS)


def first(urls, get):
    """What the first of `urls` that answers gives: `get(url, wait)` for
    each in turn, `wait` the seconds to give it (the site's own, shorter,
    or None for the caller's). The last one's error is raised when none
    answers, since that is the one a person can act on."""
    urls = [u for u in urls if u]
    for n, url in enumerate(urls):
        try:
            return get(url, SITE_WAIT_S if url.startswith(SITE) and n < len(urls) - 1 else None)
        except (OSError, ValueError, urllib.error.URLError):
            if n == len(urls) - 1:
                raise
    raise ValueError("no address to ask")


def read(urls, timeout=30, most=8 << 20, headers=None):
    """The bytes the first of `urls` that answers gives, up to `most`."""
    def get(url, wait):
        req = urllib.request.Request(url, headers={"User-Agent": "aerieos", **(headers or {})})
        with urllib.request.urlopen(req, timeout=min(timeout, wait) if wait else timeout) as r:   # noqa: S310 (the project's own addresses)
            return r.read(most + 1)
    return first(urls, get)
