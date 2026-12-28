import json
import secrets
import sqlite3
import string
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

DB = "/root/sync.db"
ROOT = "/root"


def db():
    con = sqlite3.connect(DB)
    con.execute("CREATE TABLE IF NOT EXISTS progress (code TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at INTEGER NOT NULL)")
    return con


def new_code():
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    con = db()
    for _ in range(100):
        code = "".join(secrets.choice(alphabet) for _ in range(6))
        try:
            con.execute("INSERT INTO progress(code, data, updated_at) VALUES (?, ?, 0)", (code, "{}"))
            con.commit()
            con.close()
            return code
        except sqlite3.IntegrityError:
            pass
    con.close()
    raise RuntimeError("Could not create sync code")


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def send_json(self, status, value):
        body = json.dumps(value).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if urlparse(self.path).path != "/api/sync/create":
            self.send_json(404, {"error": "not found"})
            return
        self.send_json(200, {"code": new_code()})

    def do_GET(self):
        path = urlparse(self.path).path
        if path.startswith("/api/sync/"):
            code = path.split("/")[-1].upper()
            con = db()
            row = con.execute("SELECT data FROM progress WHERE code=?", (code,)).fetchone()
            con.close()
            if not row:
                self.send_json(404, {"error": "unknown code"})
                return
            body = row[0].encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def do_PUT(self):
        path = urlparse(self.path).path
        if not path.startswith("/api/sync/"):
            self.send_json(404, {"error": "not found"})
            return
        code = path.split("/")[-1].upper()
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(min(length, 5 * 1024 * 1024))
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError
        except (ValueError, json.JSONDecodeError):
            self.send_json(400, {"error": "invalid progress"})
            return

        con = db()
        row = con.execute("SELECT code FROM progress WHERE code=?", (code,)).fetchone()
        if not row:
            con.close()
            self.send_json(404, {"error": "unknown code"})
            return
        con.execute(
            "UPDATE progress SET data=?, updated_at=? WHERE code=?",
            (json.dumps(data, ensure_ascii=False, separators=(",", ":")), __import__("time").time_ns(), code),
        )
        con.commit()
        con.close()
        self.send_json(200, {"ok": True})


if __name__ == "__main__":
    con = db()
    con.close()
    ThreadingHTTPServer(("0.0.0.0", 3000), Handler).serve_forever()
