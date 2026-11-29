#!/usr/bin/env python3
# Fibreculture Journal archive - created by Mathew Wall-Smith. Apache-2.0; see NOTICE.
"""PROVE: can a Caddy `map` keyed on redirects.map's normalised form match the
requests that real old links will make?

The idea at risk: `content/redirects.map` keys are "lower-cased host,
percent-decoded path, no trailing slash, no query". A server config built from
it works only if Caddy's `{host}{path}` arrives in that same form. If Caddy
hands over the ENCODED path, every one of the 492 keys containing a curly quote,
dash or accent misses its redirect — silently, as a 404 nobody reports.

FIRST RUN (2026-11-29): two cases died. `{host}` is NOT lower-cased, so an
upper-case Host missed; and a non-ASCII target went out as raw UTF-8 bytes in
`Location`, which crawlers and link resolvers mangle. Revised design, probed
below: match the host by SITE ADDRESS (case-insensitive in Caddy) with the map
on `{path}` alone, and percent-encode every target in the generator.

This tries to break it with the variants real citations produce: a percent-
encoded curly quote, an encoded space, a query string, an upper-case host, a
trailing slash, and a target that itself contains non-ASCII. It also checks
what Caddy puts in `Location` for such a target.

Run: python3 -I proofs/caddy-path-matching.py   (needs `caddy` on PATH)
Throwaway: starts Caddy on a free port with a temporary config, stops it.
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
import http.client

from urllib.parse import quote
SAFE = "/:?#[]@!$&'()*+,;=%-._~"
KEYS = {    # path -> target, the target percent-encoded as the generator will write it
    "/fcj-121-guattari’s-x": quote("/ok-unicode/", safe=SAFE),
    "/a b": quote("/ok-space/", safe=SAFE),
    "/plain": quote("/ok-plain/", safe=SAFE),
    "/target-unicode": quote("/papers/fcj-121-guattari’s-x/", safe=SAFE),
}
CASES = [   # (request path, Host header, expected Location or None for no redirect)
    ("/fcj-121-guattari%E2%80%99s-x", "localhost", "/ok-unicode/"),
    ("/a%20b", "localhost", "/ok-space/"),
    ("/plain?x=1&y=2", "localhost", "/ok-plain/"),
    ("/plain", "LOCALHOST", "/ok-plain/"),
    ("/plain", "LocalHost", "/ok-plain/"),
    ("/plain/", "localhost", None),          # no key with a slash: expect a MISS
    ("/target-unicode", "localhost", "/papers/fcj-121-guattari%E2%80%99s-x/"),
]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> int:
    port = free_port()
    tmp = tempfile.mkdtemp(prefix="fcj-caddy-probe-")
    entries = "\n".join(f'\t\t"{k}" "{v}"' for k, v in KEYS.items())
    caddyfile = f"""{{
\tauto_https off
\tadmin off
}}
http://localhost:{port} {{
\tmap {{path}} {{target}} {{
{entries}
\t\tdefault ""
\t}}
\t@hit expression `{{target}} != ""`
\tredir @hit {{target}} 301
\trespond "miss {{host}}{{path}}" 404
}}
"""
    path = os.path.join(tmp, "Caddyfile")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(caddyfile)
    proc = subprocess.Popen(["caddy", "run", "--config", path, "--adapter", "caddyfile"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        failures = 0
        for req, host, want in CASES:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", req, headers={"Host": host})
            r = conn.getresponse()
            got = r.getheader("Location") if r.status in (301, 302, 308) else None
            ok = got == want
            failures += not ok
            print(f"  {'ok  ' if ok else 'FAIL'}  {host:9} {req:34} -> {r.status} {got!r}"
                  + ("" if ok else f"   (expected {want!r})"))
        print("\nverdict:", "IDEA SURVIVED" if not failures else f"IDEA DIED ({failures} case(s))")
        return 1 if failures else 0
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    sys.exit(main())
