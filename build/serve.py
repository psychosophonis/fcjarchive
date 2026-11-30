#!/usr/bin/env python3
# Fibreculture Journal archive - created by Mathew Wall-Smith. Apache-2.0; see NOTICE.
"""Write the web server's configuration (a Caddyfile) for the archive.

Governed by docs/architecture.md ("Serving").

The archive lives at one address, but every citation, DOI and search result
points at the old ones: 33 issue subdomains, the apex's old paths, and the
journal's pre-2008 domain. This turns `content/redirects.json` into a Caddy
config that serves `site/` and answers each old URL with a 301 to where its
page now lives — so the redirect map is the single source of truth, and the
server config can be regenerated from it rather than hand-maintained.

Design, from `proofs/caddy-path-matching.py` (which killed a first version):

- One site block PER HOST, with a `map` keyed on `{path}` alone. Caddy
  matches site addresses case-insensitively, while `{host}` is NOT
  lower-cased — a map keyed on `{host}{path}` missed an upper-case Host.
- Every redirect target is PERCENT-ENCODED here. Caddy writes a `redir`
  target verbatim, so a raw `’` went out as raw UTF-8 bytes in `Location`,
  which crawlers and link resolvers mangle.
- Each key is written with and without a trailing slash: Caddy's `{path}`
  keeps the slash, and the map's keys do not.

The pre-2008 site (`fibreculture.org`, `journal.fibreculture.org`) answers
ONLY with redirects, never pages, so the journal has one canonical address
per article and nothing competes with it: a legacy article goes to its paper,
an issue index to its issue, and anything else to its preserved copy under
`/history/fibreculture.org/`, which is served `noindex` and is in no sitemap.

Usage:
  python3 build/serve.py --legacy-dir ../source/fibreculture-org > Caddyfile
  python3 build/serve.py --local 8080 --legacy-dir … > Caddyfile.local   # test
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from urllib.parse import quote

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "build"))
import extract  # noqa: E402  the format contract: parse_front_matter, _fold

CONTENT = os.path.join(HERE, "content")
SITE = os.path.join(HERE, "site")
APEX = "fibreculturejournal.org"
LEGACY_HOSTS = ("fibreculture.org", "www.fibreculture.org", "journal.fibreculture.org")
# Never served from the preserved legacy copy: `main/` is a PHP CMS whose
# configuration.php holds database credentials, `test/` a stray copy of the
# home page, and the rest is the rescue's own bookkeeping.
HIDDEN = ("main/", "test/", "X.htaccess", "SHA256SUMS.server", "SWEEP.tsv", ".DS_Store")
SAFE = "/:?#[]@!$&'()*+,;=%-._~"
OLD_ARTICLE = re.compile(r"^/issue(\d{1,2})/(?:issue\d{1,2}_)?([a-z_]+?)\d*(?:_print)?\.html?$", re.I)
OLD_ISSUE = re.compile(r"^/issue(\d{1,2})/(?:index\.html?)?$", re.I)


def enc(target: str) -> str:
    return quote(target, safe=SAFE)


def caddy_str(s: str) -> str:
    """A Caddyfile token: quoted, with `"` and `\\` escaped."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def with_and_without_slash(path: str) -> list[str]:
    if path in ("", "/"):
        return ["/"]
    bare = path.rstrip("/")
    return [bare, bare + "/"]


def papers_by_issue_and_surname() -> dict:
    """(issue, folded surname or surnames run together) -> [paper URL path].

    Read from `content/`, not the mirror, as every render-side tool is.
    """
    idx: dict = {}
    folder = os.path.join(CONTENT, "papers")
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".md"):
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as fh:
            meta, _ = extract.parse_front_matter(fh.read())
        authors = meta.get("authors") or []
        authors = authors if isinstance(authors, list) else [authors]
        # The same keys extract.py uses for links inside the archive: one
        # definition, so the two can never disagree about which paper an old
        # URL meant.
        for k in extract.surname_keys(authors):
            idx.setdefault((str(meta.get("issue")), k), []).append(f"/papers/{name[:-3]}/")
    return idx


def legacy_rules(legacy_dir: str | None) -> tuple[dict, int]:
    """Journal-relative path -> archive path, for legacy articles and issues.

    Keyed on the files that actually exist in the rescued legacy site, so a
    rule is written only for a page that was really there.
    """
    rules: dict[str, str] = {}
    unmatched = 0
    if not legacy_dir:
        return rules, unmatched
    idx = papers_by_issue_and_surname()
    journal = os.path.join(legacy_dir, "journal")
    for dirpath, _d, files in os.walk(journal):
        if "FCjournal Folder" in dirpath:      # the 'plain' duplicate edition
            continue
        for name in files:
            rel = "/" + os.path.relpath(os.path.join(dirpath, name), journal).replace(os.sep, "/")
            m = OLD_ISSUE.match(rel)
            if m:
                rules[rel] = f"/issues/{int(m.group(1))}/"
                continue
            m = OLD_ARTICLE.match(rel)
            if not m:
                continue
            # An issue's own abstracts and editorial pages are the issue.
            if re.fullmatch(r"(?:issue\d+_)?(abstracts|editorial)", m.group(2), re.I):
                rules[rel] = f"/issues/{int(m.group(1))}/"
                continue
            hits = extract.match_old_article(str(int(m.group(1))), m.group(2), idx)
            if len(hits) == 1:
                rules[rel] = hits[0]
            else:
                unmatched += 1                 # ambiguous or absent: the history copy answers
    for n in range(1, 16):                     # issue directories themselves
        rules.setdefault(f"/issue{n}/", f"/issues/{n}/")
    return rules, unmatched


def map_block(entries: dict[str, str], default: str = '""') -> list[str]:
    out = ["\t\tmap {path} {target} {"]
    for key in sorted(entries):
        out.append(f"\t\t\t{caddy_str(key)} {caddy_str(entries[key])}")
    out.append(f"\t\t\tdefault {default}")
    out.append("\t\t}")
    return out


def build(*, site_root: str, history_root: str | None, legacy_dir: str | None, lists_root: str | None = None,
          local_port: int | None) -> tuple[str, dict]:
    with open(os.path.join(CONTENT, "redirects.json"), encoding="utf-8") as fh:
        rmap = json.load(fh)
    scheme = "http" if local_port else "https"
    port = f":{local_port}" if local_port else ""
    origin = f"{scheme}://{APEX}{port}"

    def addr(host: str) -> str:
        return f"http://{host}{port}" if local_port else host

    by_host: dict[str, dict[str, str]] = {}
    for key, target in rmap["exact"].items():
        host, _, path = key.partition("/")
        by_host.setdefault(host, {})
        for p in with_and_without_slash("/" + path):
            by_host[host][p] = target
    fallback = rmap.get("host_fallback", {})
    hosts = sorted(set(by_host) | set(fallback))
    stats = {"hosts": 0, "rules": 0, "apex_rules_skipped_as_live": 0}
    lines = ["# GENERATED by build/serve.py from content/redirects.json — do not edit.", "{"]
    if local_port:
        lines += ["\tauto_https off", "\tadmin off"]
    lines += ["}", ""]

    # ---- the archive itself
    apex = by_host.pop(APEX, {})
    live = {}
    for path, target in apex.items():
        # An old apex path that is ALSO a page of the new site is served, not
        # redirected: the site wins on its own domain.
        disk = os.path.join(SITE, path.lstrip("/"))
        if path == "/" or os.path.isfile(disk) or os.path.isfile(os.path.join(disk, "index.html")):
            stats["apex_rules_skipped_as_live"] += 1
            continue
        live[path] = enc(target)
    lines += [f"{addr(APEX)} {{", f"\troot * {site_root}", "\tencode zstd gzip"]
    if history_root:
        # INSIDE the handler, not beside it: Caddy runs `handle_path` before
        # `respond`, so a 404 rule at site level would never fire and
        # main/configuration.php would be served. Within the handler `respond`
        # runs before `file_server`, which is the order needed.
        hidden = " ".join(f"/{h}*" if h.endswith("/") else f"/{h}" for h in HIDDEN)
        lines += ["\thandle_path /history/fibreculture.org/* {",
                  f"\t\troot * {history_root}",
                  '\t\theader X-Robots-Tag "noindex, nofollow"',
                  "\t\t@hidden path " + hidden, "\t\trespond @hidden 404",
                  "\t\tfile_server", "\t}"]
    if lists_root:
        # The network's mailing-list archive (fibreculture-history/lists),
        # linked from the journal's header row. History like fibreculture.org:
        # noindex, in no sitemap. Its search index (lists/pagefind/) is built
        # on the server by search.py and served like any file.
        lines += ["\thandle_path /history/lists/* {",
                  f"\t\troot * {lists_root}",
                  '\t\theader X-Robots-Tag "noindex, nofollow"',
                  "\t\tfile_server", "\t}"]
    # The map's contract (`note` in redirects.json): exact first, then the
    # host's fallback, otherwise 404. The apex has a fallback too, applied only
    # where the path is neither an old URL nor a page of the new site.
    apex_fallback = enc(rmap.get("host_fallback", {}).get(APEX, ""))
    tail = ([f"\t\t@missing not file {{path}} {{path}}/index.html",
             f"\t\tredir @missing {apex_fallback} 301"] if apex_fallback else [])
    lines += ["\troute {"] + map_block(live) + [
        '\t\t@old expression `{target} != ""`', "\t\tredir @old {target} 301"] + tail + [
        "\t}", "\tfile_server", "}", ""]
    stats["hosts"] += 1
    stats["rules"] += len(live)
    lines += [f"{addr('www.' + APEX)} {{", f"\tredir {origin}{{uri}} 301", "}", ""]
    stats["hosts"] += 1

    # ---- the 33 old issue hosts: an exact rule, else the host's issue page
    for host in hosts:
        if host in (APEX, "www." + APEX):
            continue
        entries = {p: enc(origin + t) for p, t in by_host.get(host, {}).items()}
        default = caddy_str(enc(origin + fallback.get(host, "/")))
        lines += [f"{addr(host)} {{"] + map_block(entries, default) + [
            "\tredir {target} 301", "}", ""]
        stats["hosts"] += 1
        stats["rules"] += len(entries)

    # ---- the pre-2008 domain: redirects only, never pages
    rules, unmatched = legacy_rules(legacy_dir)
    stats["legacy_article_rules"] = sum(1 for v in rules.values() if v.startswith("/papers/"))
    stats["legacy_unmatched_articles"] = unmatched
    journal_map = {p: enc(origin + t) for k, t in rules.items() for p in with_and_without_slash(k)}
    journal_map.update({p: enc(origin + "/") for p in ("/", "/index.html")})
    root_map = {"/journal" + p: t for p, t in journal_map.items()}
    # fibreculture.org opens on the network's own historical home page (Mat,
    # 2026-11-29) — the network was not the journal, and its address should
    # land on its history. journal.fibreculture.org/ (above) still lands on the
    # journal: that host WAS the journal.
    root_map.update({p: enc(origin + "/history/fibreculture.org/") for p in ("/", "/index.html")})
    for host, entries, prefix in (("journal.fibreculture.org", journal_map, "/journal"),
                                  ("fibreculture.org", root_map, ""),
                                  ("www.fibreculture.org", root_map, "")):
        lines += [f"{addr(host)} {{", "\troute {"] + map_block(entries) + [
            '\t\t@known expression `{target} != ""`', "\t\tredir @known {target} 301",
            f"\t\tredir {origin}/history/fibreculture.org{prefix}{{uri}} 301", "\t}", "}", ""]
        stats["hosts"] += 1
    return "\n".join(lines), stats


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--site-root", default=SITE, help="where site/ is on the server")
    ap.add_argument("--legacy-dir", help="the rescued legacy site, to write its redirects")
    ap.add_argument("--history-root", help="where that copy is on the server (default: --legacy-dir)")
    ap.add_argument("--lists-root", help="the list archive on the server (default: lists/ beside the history copy)")
    ap.add_argument("--local", type=int, metavar="PORT", help="plain HTTP on PORT, for testing")
    a = ap.parse_args()
    history = a.history_root or (os.path.abspath(a.legacy_dir) if a.legacy_dir else None)
    lists = a.lists_root or (os.path.join(os.path.dirname(history.rstrip("/")), "lists") if history else None)
    if lists and not os.path.isdir(lists):
        lists = None
    text, stats = build(site_root=os.path.abspath(a.site_root),
                        history_root=history, lists_root=lists,
                        legacy_dir=a.legacy_dir, local_port=a.local)
    sys.stdout.write(text + "\n")
    print("serve: " + ", ".join(f"{k} {v}" for k, v in stats.items()), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
