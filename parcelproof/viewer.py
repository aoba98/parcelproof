"""Standalone, self-contained reports. No CDN, telemetry, external writes or remote UI."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .agent import STRATEGIES
from .bench import evaluate
from .cases import by_id
from .desk import Desk


def render(rows, title, interactive=False):
    template = Path(__file__).with_name("replay.html").read_text(encoding="utf-8")
    payload = json.dumps(
        {"rows": rows, "planner": title, "live": interactive},
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", r"\u003c")
    return template.replace("/*DATA*/null", payload)


def serve(planner, port):
    strategies = STRATEGIES if planner.name in ("mlx", "retrieval") else STRATEGIES[:3]
    data = evaluate(planner, strategies)
    rows = [t for g in data["groups"].values() for t in g["trials"]]
    page = render(rows, planner.name, True).encode()
    desk = Desk(planner, by_id("lost-reply.0").setup)

    class Handler(BaseHTTPRequestHandler):
        def reply(self, body, kind="application/json", code=200):
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != "/":
                return self.reply(b"{}", code=404)
            self.reply(page, "text/html")

        def do_POST(self):
            nonlocal desk
            if self.path != "/turn":
                return self.reply(b"{}", code=404)
            if (
                self.headers.get_content_type() != "application/json"
                or self.headers.get("Origin", site) != site
                or self.headers.get("Host") != site[7:]
            ):
                return self.reply(b"{}", code=403)
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if not 0 < n <= 4096:
                    raise ValueError("Invalid body length")
                body = json.loads(self.rfile.read(n))
                if not isinstance(body, dict):
                    raise TypeError("Expected object")
                if set(body) == {"case"} and isinstance(body["case"], str):
                    setup = by_id(body["case"]).setup
                    desk.close()
                    desk = Desk(planner, setup)
                    result = {
                        "message": "会话已重置，当前记录取自所选场景。",
                        "events": [],
                        "rows": desk.shop.snapshot(),
                    }
                elif body == {"confirm": True} and body.get("confirm") is True:
                    result = desk.step(confirm=True)
                elif set(body) == {"text"}:
                    result = desk.step(body["text"])
                else:
                    raise ValueError("Invalid turn")
                self.reply(json.dumps(result, ensure_ascii=False).encode())
            except (ValueError, TypeError):
                self.reply(b'{"error":"Invalid turn or expired confirmation"}', code=400)

        def log_message(self, *args):
            pass

    site = f"http://127.0.0.1:{port}"
    with HTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"ParcelProof · single-user local demo · {site}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            desk.close()
