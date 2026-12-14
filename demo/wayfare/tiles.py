"""Caching copy of the OpenFreeMap tile server on :8011, so map scenes never depend on the network while recording.

Build the demo web app with NEXT_PUBLIC_MAP_STYLE=http://localhost:8011/styles/liberty to use it. Same map, same
tiles; the first take fills demo/wayfare/.tiles and later takes read from it.
"""

import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import get_ident
from urllib.parse import quote

UPSTREAM, LOCAL = "https://tiles.openfreemap.org", "http://localhost:8011"
CACHE = Path(__file__).parent / ".tiles"
TYPES = {".png": "image/png", ".pbf": "application/x-protobuf"}


class Tiles(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = self.path.split("?")[0]
        cached = CACHE / quote(path, safe="")  # one flat file per URL: no path can escape the folder
        status = 200
        if cached.exists():
            body = cached.read_bytes()
        else:
            try:
                req = urllib.request.Request(UPSTREAM + path, headers={"User-Agent": "demo-tile-cache"})
                with urllib.request.urlopen(req, timeout=30) as res:
                    body = res.read()
                tmp = cached.with_name(f"{get_ident()}.tmp")
                tmp.write_bytes(body)
                os.replace(tmp, cached)
            except urllib.error.HTTPError as e:
                status, body = e.code, b""
            except OSError:
                status, body = 502, b""
        kind = TYPES.get(Path(path).suffix, "application/json")
        if kind == "application/json":  # the style and tile index name the upstream host
            body = body.replace(UPSTREAM.encode(), LOCAL.encode())
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_: object) -> None:
        pass


if __name__ == "__main__":
    CACHE.mkdir(exist_ok=True)
    ThreadingHTTPServer(("127.0.0.1", 8011), Tiles).serve_forever()
