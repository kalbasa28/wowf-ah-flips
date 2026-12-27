"""The web server: one page, one report, one price check. Read only."""
import base64, hmac, json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import feeds
from .config import HOST, PASSWORD, PORT, USER, WEB
from .money import parse_money
from .rules import judge_to_blackwater, judge_to_horde

FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/style.css": ("style.css", "text/css"), "/icon.svg": ("icon.svg", "image/svg+xml"),
         "/market.svg": ("market.svg", "image/svg+xml")}
one_check = threading.Lock()


class BadInput(Exception):
    """Something the person typed. The message is shown to them."""


def check_item(watcher, q):
    """Buy or skip for one item, with the person's own prices where given."""
    m = watcher.market
    if not m:
        raise BadInput("The first scan is still running. Try again in a minute.")

    def price(key):
        try:
            return parse_money(q[key]) if q.get(key, "").strip() else None
        except ValueError as e:
            raise BadInput(str(e))

    def whole(key):
        v = q.get(key, "").strip().replace(",", "")
        if v and not (v.isdigit() and len(v) < 9):
            raise BadInput(f"Write a whole number, not {v!r}")
        return int(v) if v else None

    name = q.get("item", "").strip()[:80]
    if not name:
        raise BadInput("Type an item name.")
    if name.isdigit():
        item = int(name)
    else:
        hits = feeds.search(name)
        exact = [h for h in hits if h["name"].lower() == name.lower()]
        if not exact:
            close = ", ".join(h["name"] for h in hits[:5])
            raise BadInput(f"No item with that exact name. Did you mean: {close}?" if close else "No item with that name is listed.")
        item = exact[0]["id"]
    if q.get("direction") == "to_blackwater":
        own = {s: price(k) for s, k in (("horde", "horde"), ("neutral", "blackwater"), ("alliance", "alliance"))}
        r = judge_to_blackwater(m, watcher.rules, item, {s: v for s, v in own.items() if v})
    else:
        r = judge_to_horde(m, watcher.rules, item, buy=price("blackwater"), sell=price("horde"),
                           sold=whole("sold"), count=whole("count"))
    if not r:
        raise BadInput("That item is not listed on both sides. Enter the missing price yourself.")
    return r


def make_handler(watcher):
    expected = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()

    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def reply(self, code, body, kind="application/json", **headers):
            body = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            for k, v in {"Content-Type": kind if kind == "image/jpeg" else f"{kind}; charset=utf-8", "Content-Length": str(len(body)),
                         "Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff",
                         "X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer",
                         "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'", **headers}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == "/healthz":
                return self.reply(200, {"ok": True})
            if PASSWORD and not hmac.compare_digest((self.headers.get("Authorization") or "").encode(), expected.encode()):
                return self.reply(401, {"error": "Password needed"}, **{"WWW-Authenticate": 'Basic realm="AH flips"'})
            if url.path in FILES:
                name, kind = FILES[url.path]
                return self.reply(200, (WEB / name).read_bytes(), kind)
            if url.path.startswith("/icon/"):
                picture = feeds.icon(url.path[6:].removesuffix(".jpg"))
                if picture:
                    return self.reply(200, picture, "image/jpeg", **{"Cache-Control": "private, max-age=604800"})
                return self.reply(404, {"error": "No such icon"})
            if url.path == "/api/report":
                return self.reply(200, watcher.status())
            if url.path == "/api/check":
                try:
                    with one_check:      # one at a time: be gentle with the sources
                        q = {k: v[0] for k, v in parse_qs(url.query).items()}
                        return self.reply(200, check_item(watcher, q))
                except BadInput as e:
                    return self.reply(400, {"error": str(e)})
                except Exception as e:
                    print("check failed:", repr(e), flush=True)
                    return self.reply(502, {"error": "Could not read the data sources. Try again in a minute."})
            self.reply(404, {"error": "Not found"})

        def log_message(self, *args):
            pass

    return Handler


def serve(watcher):
    if HOST not in ("127.0.0.1", "localhost", "::1") and not PASSWORD:
        raise SystemExit("Set AH_PASSWORD before opening this to other machines.")
    server = ThreadingHTTPServer((HOST, PORT), make_handler(watcher))
    server.daemon_threads = True
    print(f"Page on http://{HOST}:{PORT}", flush=True)
    server.serve_forever()
