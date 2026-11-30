#!/usr/bin/env python3
# Fibreculture Journal archive - created by Mathew Wall-Smith. Apache-2.0; see NOTICE.
"""Build the search index for `site/`, after generate.py.

Governed by docs/architecture.md ("Search").

Pagefind reads the generated HTML and writes a static index beside it:
plain files, served like any page, with no server process. The index covers
papers and issue editorials only; the site header and footer are marked
`data-pagefind-ignore`, or every page would match every issue title.

The binary is pinned (PAGEFIND_VERSION) and found, in order, at $PAGEFIND, on
PATH, or not at all. Without it the site still builds and serves; only
search is missing, and this says so and exits non-zero. The deploy script
installs the pinned release.

The same script indexes the list archive (fibreculture-history/lists) when
given its paths, so both indexes come from one pinned tool:

  python3 build/search.py                                    # the journal
  python3 build/search.py --site /srv/fibreculture-history/lists \\
      --glob '**/*.html' --out /srv/fibreculture-history/lists/pagefind
  (only message pages carry data-pagefind-body, so only they are indexed)
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")
PAGEFIND_VERSION = "1.6.0"
JOURNAL_GLOB = "{papers,issues}/**/*.html"


def find_pagefind() -> str | None:
    return os.environ.get("PAGEFIND") or shutil.which("pagefind")


def build(site: str, glob: str, out: str) -> int:
    binary = find_pagefind()
    if not binary:
        print(f"search.py: pagefind {PAGEFIND_VERSION} not found (set $PAGEFIND or put it on PATH); "
              "the site is built, search is not", file=sys.stderr)
        return 2
    version = subprocess.run([binary, "--version"], capture_output=True, text=True).stdout.strip()
    if PAGEFIND_VERSION not in version:
        print(f"search.py: expected pagefind {PAGEFIND_VERSION}, found {version!r}", file=sys.stderr)
        return 2
    return subprocess.run([binary, "--site", site, "--glob", glob, "--output-path", out]).returncode


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--site", default=SITE)
    ap.add_argument("--glob", default=JOURNAL_GLOB)
    ap.add_argument("--out", default=os.path.join(SITE, "search", "pagefind"))
    a = ap.parse_args()
    sys.exit(build(a.site, a.glob, a.out))


if __name__ == "__main__":
    main()
