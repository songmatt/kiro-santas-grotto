"""Serves the board under /app/ on port 8081. PUT /app/board.json saves card positions."""
import json, os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
PREFIX = "/app/"
MAX_BYTES = 100_000


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def translate_path(self, path):
        path = path.split("?", 1)[0]
        if path == PREFIX.rstrip("/"):
            path = PREFIX
        if path.startswith(PREFIX):
            path = "/" + path[len(PREFIX):]
        else:
            path = "/__missing__"
        return super().translate_path(path)

    def do_PUT(self):
        if self.path.split("?", 1)[0] != PREFIX + "board.json":
            return self.send_error(404)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= MAX_BYTES:
                return self.send_error(413)
            data = json.loads(self.rfile.read(n))
            if not (isinstance(data, dict) and isinstance(data.get("cards"), list)
                    and isinstance(data.get("columns"), list)):
                return self.send_error(400)
        except (ValueError, UnicodeDecodeError):
            return self.send_error(400)
        tmp = os.path.join(ROOT, "board.json.tmp")
        with open(tmp, "w") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, os.path.join(ROOT, "board.json"))
        self.send_response(204)
        self.end_headers()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8081), Handler).serve_forever()
