#!/usr/bin/env python3
# Fibreculture Journal archive - created by Mathew Wall-Smith. Apache-2.0; see NOTICE.
"""Local preview: the journal (`site/`) at /, and the history repo beside this
one at /history/, the way the live server's Caddy config serves them. Plain
`http.server -d site` cannot show the list archive or the journal's links into it.

Run:  python3 build/preview.py [port]     (default 8766; then http://127.0.0.1:8766/)
"""
import http.server
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOURNAL = os.path.join(ROOT, "site")
HISTORY = os.path.join(os.path.dirname(ROOT), "fibreculture-history")


class Handler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        # Each request picks its root by prefix, as Caddy's handle_path does.
        if path.startswith("/history/"):
            self.directory = HISTORY
            path = path[len("/history"):]
        else:
            self.directory = JOURNAL
        return super().translate_path(path)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8766
    print(f"http://127.0.0.1:{port}/")
    http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
