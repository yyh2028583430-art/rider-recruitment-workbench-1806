"""Local webhook receiver for manual verification: python scripts/webhook_receiver.py [port]"""
import hashlib
import hmac
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

SECRET = "whsec_demo_secret_1806"
SEEN: set[str] = set()


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        ts = self.headers.get("X-Timestamp", "")
        sig = self.headers.get("X-Signature", "")
        key = self.headers.get("X-Idempotency-Key", "")
        expected = "sha256=" + hmac.new(
            SECRET.encode("utf-8"), ts.encode("ascii") + b"." + raw, hashlib.sha256
        ).hexdigest()
        valid = (
            ts.isdigit()
            and abs(int(time.time()) - int(ts)) <= 300
            and hmac.compare_digest(expected, sig)
        )
        if not valid:
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"code":"INVALID_SIGNATURE","message":"invalid"}')
            return
        if key in SEEN:
            body = json.dumps({"duplicate": True}).encode()
            self.send_response(200)
        else:
            SEEN.add(key)
            print("event", self.headers.get("X-Event-Type"), key, flush=True)
            body = b'{"ok":true}'
            self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9000
    print(f"receiver listening on :{port}", flush=True)
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()
