"""Starts the real server with invented sites and a slow local source.

The interface tests use it, and it is handy for trying things out in a browser.
"""

import base64
import json
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

import uvicorn

from media_inbox.app import create_app
from media_inbox.config import Config
from media_inbox.db import Database

PORT = 8797
SITES = {
    "clips": (
        '["video", "audio"]',
        "single = ['/single']\noembed = \"http://127.0.0.1:8796/oembed\"\n",
    ),
    "tunes": ('["audio"]', ""),
    "photos": ('["images"]', ""),
}
MODULE = """
import time

from media_inbox.sites import Entry, Item

SOURCE = "http://127.0.0.1:{port}"
COLORS = ["f0a03c", "8fd3e8", "2f7d6d", "4b2a7b"]


def picture(text):
    return f"{{SOURCE}}/picture/{{COLORS[len(text) % 4]}}.svg"


def inspect(context, url):
    name = url.rstrip("/").rsplit("/", 1)[-1]
    title = name.replace("-", " ").capitalize()
    if name.startswith(("single", "slow-page")):
        time.sleep(1.5)
    # Only reading it shows that there is no video.
    kinds = ["audio"] if "sound" in name else []
    if "broken" in name:
        raise ValueError("This page does not exist.")
    if "long" in name:
        names = [f"{{['\u00c2me', 'Solomun', 'Recondite'][n % 3]}} {{['live', 'mix'][n % 2]}} {{n}}"
            for n in range(60)]
        entries = [Entry(f"{{url}}/fast-{{n}}", name) for n, name in enumerate(names)]
        return Item(title=title, entries=entries)
    if "list" in name:
        parts = [f"{{url}}/part-{{n}}" for n in range(context.page * 10 - 9, context.page * 10 + 1)]
        titles = [part.rsplit("/", 1)[-1].replace("-", " ").capitalize() for part in parts]
        entries = [Entry(p, t, "", picture(p)) for p, t in zip(parts, titles)]
        single = f"{{url}}/fast-only" if "both" in name else ""
        # A mix never ends; only the next page tells whether there is one.
        endless = "endless" in name
        pages = context.page + 1 if endless else 2
        return Item(title=title, entries=entries, pages=pages, single_url=single, open_end=endless)
    if "photos" in url:
        images = [f"{{SOURCE}}/{{n}}.png" for n in range(3)]
        return Item(title=title, id=name, images=images, thumbnail=picture(name))
    speed = "fast" if "fast" in name else "slow"
    return Item(title=title, id=url, media_url=f"{{SOURCE}}/{{speed}}/clip.mp4", kinds=kinds,
        tags=["nature"], performers=["Ann Example"], thumbnail=picture(name))
"""


class Source(BaseHTTPRequestHandler):
    """Serves one video quickly or slowly, and small pictures."""

    video = b""

    codes: dict[str, str] = {}

    def provider(self) -> bool:
        """A sign-in provider where everybody is the same person and nobody has to type."""
        issuer = f"http://127.0.0.1:{self.server.server_address[1]}/provider"
        if self.path.startswith("/provider/.well-known/"):
            data = {
                "issuer": issuer,
                "authorization_endpoint": f"{issuer}/authorize",
                "token_endpoint": f"{issuer}/token",
            }
        elif self.path.startswith("/provider/authorize"):
            query = dict(parse_qsl(urlsplit(self.path).query))
            self.codes[query["state"]] = query["nonce"]
            back = urlencode({"code": query["state"], "state": query["state"]})
            self.send_response(302)
            self.send_header("Location", f"{query['redirect_uri']}?{back}")
            self.end_headers()
            return True
        elif self.path == "/provider/token":
            form = dict(parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode()))
            claims = {
                "iss": issuer, "aud": "inbox", "sub": "1", "name": "Sam", "groups": ["family"],
                "nonce": self.codes.pop(form["code"]), "exp": time.time() + 60,
                "auth_time": time.time(),
            }  # fmt: skip
            content = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode()
            data = {"id_token": f"e30.{content}.x"}
        else:
            return False
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())
        return True

    def do_POST(self) -> None:
        self.provider()

    def do_GET(self) -> None:
        if self.provider():
            return
        if self.path.startswith("/oembed"):
            # Only some links have a preview, like private videos elsewhere.
            name = dict(parse_qsl(urlsplit(self.path).query))["url"].rsplit("/", 1)[-1]
            self.send_response(200 if "preview" in name else 401)
            self.end_headers()
            self.wfile.write(json.dumps({"title": name.replace("-", " ").capitalize()}).encode())
            return
        picture = self.path.startswith("/picture/")
        body, kind = self.video, "video/mp4"
        if picture or self.path.endswith(".png"):
            color = self.path.split("/")[-1].removesuffix(".svg") if picture else "2438d6"
            body = (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 75">'
                f'<path fill="#{color}" d="M0 0h120v75H0z"/>'
                '<path d="M0 55l34-30 26 26 18-14 42 30v8H0z" fill="#0004"/></svg>'
            ).encode()
            kind = "image/svg+xml" if picture else "image/png"
        start = int(self.headers.get("Range", "bytes=0-").split("=")[1].split("-")[0])
        self.send_response(206 if "Range" in self.headers else 200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body) - start))
        self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
        self.end_headers()
        step = 8192
        try:
            for position in range(start, len(body), step):
                self.wfile.write(body[position : position + step])
                if self.path.startswith("/slow/"):
                    time.sleep(0.25)
        except OSError:
            pass

    do_HEAD = do_GET

    def log_message(self, *_: Any) -> None:
        pass


def main() -> None:
    """Prepare everything in a temporary folder and run until stopped."""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        clip = root / "clip.mp4"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=8",
             "-f", "lavfi", "-i", "sine=d=8", "-shortest", "-b:v", "1000k", str(clip)],
            check=True,
        )  # fmt: skip
        Source.video = clip.read_bytes()
        source = ThreadingHTTPServer(("127.0.0.1", 8796), Source)
        source.daemon_threads = True
        threading.Thread(target=source.serve_forever, daemon=True).start()

        package = root / "config/packages/demo"
        for name, (kinds, extra) in SITES.items():
            site = package / "sites" / name
            site.mkdir(parents=True)
            (site / "site.toml").write_text(
                f'name = "{name.capitalize()}"\nurls = ["{name}.example"]\nkinds = {kinds}\n{extra}'
            )
            (site / "module.py").write_text(MODULE.format(port=source.server_port))
        (package / "package.toml").write_text(
            'id = "demo"\nname = "Demo"\nversion = "1"\napi = 1\n'
        )
        (root / "downloads").mkdir()
        config = Config(root / "config", root / "downloads", port=PORT, allow_private_urls=True)
        database = Database(config.config_dir / "media-inbox.db")
        database.save_setting("ytdlp_auto_update", "off")
        database.close()
        print(f"Open http://127.0.0.1:{PORT}", file=sys.stderr)
        uvicorn.run(create_app(config), port=PORT, log_level="warning", timeout_graceful_shutdown=1)


if __name__ == "__main__":
    main()
