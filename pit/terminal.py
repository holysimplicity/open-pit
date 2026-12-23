"""Local web terminal. Standard library only, listens on this computer only."""
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PAGE = Path(__file__).with_name("terminal.html")


def payload(desk, mode, start):
    if mode == "desk" and desk.account:
        result, bars, benchmark = desk.status()
    else:
        mode = "replay"
        result, bars, benchmark = desk.backtest(start)
    calendar = [b[0] for b in benchmark]
    first = max(0, sum(1 for d in calendar if d < result["start"]) - 130)
    calendar = calendar[first:]
    keep = ("capital", "start", "curve", "fills", "trades", "orders", "rules", "blocked", "stopped", "guard", "stale")
    return dict({k: result[k] for k in keep}, mode=mode, account=bool(desk.account), calendar=calendar,
                markets=desk.config["markets"], benchmark=desk.config["benchmark"],
                bars={s: [b for b in rows if b[0] >= calendar[0]]
                      for s, rows in {**bars, desk.config["benchmark"]: benchmark}.items()})


def serve(desk, port, browser=True):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if url.path == "/":
                    return self.reply(200, "text/html; charset=utf-8", PAGE.read_bytes())
                if url.path == "/data":
                    body = payload(desk, query.get("mode", "desk"), query.get("start", "2026-01-01"))
                    return self.reply(200, "application/json", json.dumps(body).encode())
                self.reply(404, "text/plain", b"not found")
            except Exception as error:
                self.reply(500, "text/plain; charset=utf-8", str(error).encode())

        def reply(self, code, kind, body):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    address = f"http://127.0.0.1:{port}"
    print(f"Terminal: {address}   (Ctrl+C to close)")
    if browser:
        threading.Timer(0.5, webbrowser.open, [address]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
