#!/usr/bin/env python3
# Fibreculture Journal archive - created by Mathew Wall-Smith. Apache-2.0; see NOTICE.
"""Tests for build/serve.py — docs/architecture.md, "Serving".

Not a check of the config's TEXT: a real Caddy is started on the generated
config and every old URL in the redirect map is requested, so what is
asserted is what a citation, a DOI or a crawler will actually get.
Skips (with a reason) where Caddy or a built site/ is absent.
"""
from __future__ import annotations

import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.parse import quote, urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "build"))
import serve  # noqa: E402

SITE = os.path.join(ROOT, "site")
LEGACY = os.path.join(os.path.dirname(ROOT), "source", "fibreculture-org")
LISTS = os.path.join(os.path.dirname(ROOT), "fibreculture-history", "lists")
HAVE = shutil.which("caddy") and os.path.isfile(os.path.join(SITE, "index.html"))
needs_server = unittest.skipUnless(HAVE, "needs `caddy` on PATH and a built site/")


@needs_server
class TestTheServedArchive(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            cls.port = s.getsockname()[1]
        legacy = LEGACY if os.path.isdir(LEGACY) else None
        cls.has_legacy = bool(legacy)
        lists = LISTS if os.path.isdir(LISTS) else None
        text, cls.stats = serve.build(site_root=SITE, history_root=legacy,
                                      legacy_dir=legacy, lists_root=lists, local_port=cls.port)
        cls.tmp = tempfile.mkdtemp(prefix="fcj-serve-")
        path = os.path.join(cls.tmp, "Caddyfile")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        cls.proc = subprocess.Popen(["caddy", "run", "--config", path, "--adapter", "caddyfile"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", cls.port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        cls.origin = f"http://{serve.APEX}:{cls.port}"
        with open(os.path.join(ROOT, "content", "redirects.json"), encoding="utf-8") as fh:
            cls.rmap = json.load(fh)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=10)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def get(self, host: str, path: str):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", path, headers={"Host": host})
        r = conn.getresponse()
        r.read()
        return r.status, r.getheader("Location"), r

    def expect(self, target: str) -> str:
        """What `Location` must be for a map target."""
        return self.origin + quote(target, safe=serve.SAFE)

    def test_every_rule_in_the_map_redirects_to_its_page(self):
        wrong = []
        for key, target in self.rmap["exact"].items():
            host, _, path = key.partition("/")
            if host == serve.APEX:
                continue                      # tested separately: relative targets
            for p in serve.with_and_without_slash("/" + path):
                status, loc, _ = self.get(host, quote(p, safe="/"))
                if status != 301 or loc != self.expect(target):
                    wrong.append((key, p, status, loc))
        self.assertEqual(wrong[:5], [], f"{len(wrong)} rule(s) misdirected")

    def test_every_redirect_target_is_a_page_that_loads(self):
        missing = []
        for target in sorted(set(self.rmap["exact"].values()) | set(self.rmap["host_fallback"].values())):
            status, _, _ = self.get(serve.APEX, quote(target, safe="/"))
            if status != 200:
                missing.append((target, status))
        self.assertEqual(missing, [], "a redirect lands on a page that does not load")

    def test_apex_old_paths_redirect_and_new_ones_are_served(self):
        apex = {k.partition("/")[2]: v for k, v in self.rmap["exact"].items()
                if k.startswith(serve.APEX + "/")}
        wrong = []
        for path, target in apex.items():
            if not path:
                continue
            status, loc, _ = self.get(serve.APEX, quote("/" + path, safe="/"))
            if status != 301 or loc != quote(target, safe=serve.SAFE):
                wrong.append((path, status, loc))
        self.assertEqual(wrong[:5], [], f"{len(wrong)} apex rule(s) misdirected")
        self.assertEqual(self.get(serve.APEX, "/")[0], 200)
        self.assertEqual(self.get(serve.APEX, "/papers/fcj-001/")[0], 200)

    def test_an_unmapped_old_url_falls_back_to_its_issue(self):
        for host, target in self.rmap["host_fallback"].items():
            status, loc, _ = self.get(host, "/no-such-page-ever-existed/?x=1")
            # Same-host redirects on the apex are relative; the old hosts send absolute ones.
            want = quote(target, safe=serve.SAFE) if host == serve.APEX else self.expect(target)
            self.assertEqual((status, loc), (301, want), host)

    def test_variants_of_an_old_url_land_in_the_same_place(self):
        key = next(k for k in self.rmap["exact"] if "’" in k and not k.startswith(serve.APEX))
        host, _, path = key.partition("/")
        want = self.expect(self.rmap["exact"][key])
        for h, p in ((host, quote("/" + path)), (host.upper(), quote("/" + path)),
                     (host, quote("/" + path) + "?utm_source=x"), (host, quote("/" + path) + "/")):
            self.assertEqual(self.get(h, p)[:2], (301, want), (h, p))

    def test_www_goes_to_the_apex(self):
        status, loc, _ = self.get("www." + serve.APEX, "/papers/fcj-001/")
        self.assertEqual((status, loc), (301, self.origin + "/papers/fcj-001/"))

    @unittest.skipUnless(os.path.isdir(LEGACY), "legacy site not rescued here")
    def test_the_pre_2008_domain_only_redirects(self):
        # an article -> its paper, on both of the domain's spellings
        for host, path in (("journal.fibreculture.org", "/issue5/kucklich.html"),
                           ("fibreculture.org", "/journal/issue5/kucklich.html")):
            status, loc, _ = self.get(host, path)
            self.assertEqual(status, 301, (host, path))
            self.assertIn("/papers/fcj-025", loc, (host, path))
        # an issue -> the issue
        self.assertEqual(self.get("journal.fibreculture.org", "/issue7/")[:2],
                         (301, self.origin + "/issues/7/"))
        # the network's address -> its historical home page; the journal's
        # old host -> the journal
        for host in ("fibreculture.org", "www.fibreculture.org"):
            self.assertEqual(self.get(host, "/")[:2],
                             (301, self.origin + "/history/fibreculture.org/"), host)
        self.assertEqual(self.get("journal.fibreculture.org", "/")[:2], (301, self.origin + "/"))
        # anything else -> its preserved copy, never served at the old address
        status, loc, _ = self.get("fibreculture.org", "/events.html")
        self.assertEqual((status, loc), (301, self.origin + "/history/fibreculture.org/events.html"))

    @unittest.skipUnless(os.path.isdir(LEGACY), "legacy site not rescued here")
    def test_the_history_copy_is_served_but_never_indexed(self):
        status, _, r = self.get(serve.APEX, "/history/fibreculture.org/events.html")
        self.assertEqual(status, 200)
        self.assertIn("noindex", r.getheader("X-Robots-Tag") or "")
        with open(os.path.join(SITE, "sitemap.xml"), encoding="utf-8") as fh:
            self.assertNotIn("/history/", fh.read())

    @unittest.skipUnless(os.path.isfile(os.path.join(LISTS, "index.html")), "list archive not rendered here")
    def test_the_list_archive_is_served_but_never_indexed(self):
        status, _, r = self.get(serve.APEX, "/history/lists/")
        self.assertEqual(status, 200)
        self.assertIn("noindex", r.getheader("X-Robots-Tag") or "")

    @unittest.skipUnless(os.path.isdir(LEGACY), "legacy site not rescued here")
    def test_the_old_cms_and_its_credentials_are_never_served(self):
        for p in ("/history/fibreculture.org/main/configuration.php",
                  "/history/fibreculture.org/main/index.php",
                  "/history/fibreculture.org/X.htaccess",
                  "/history/fibreculture.org/SHA256SUMS.server"):
            self.assertEqual(self.get(serve.APEX, p)[0], 404, p)


if __name__ == "__main__":
    unittest.main()
