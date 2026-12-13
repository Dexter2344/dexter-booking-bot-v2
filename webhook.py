"""Official WhatsApp Cloud API webhook receiver (stdlib http.server only).

Run:  WHATSAPP_VERIFY_TOKEN=... python3 webhook.py [port]
Meta verification: GET /webhook?hub.mode=subscribe&hub.verify_token=...&hub.challenge=...
Incoming messages: POST /webhook (Cloud API JSON). Replies go via Graph API
when WHATSAPP_TOKEN + PHONE_NUMBER_ID are set, else dry-run logged.
Never hardcode secrets — env vars only.
"""
import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs
from bot import Engine, send_whatsapp

engine = Engine()


def parse_messages(payload):
    """Yield (phone, text) from a Cloud API webhook payload."""
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for msg in change.get("value", {}).get("messages", []):
                if msg.get("type") == "text":
                    yield msg["from"], msg["text"]["body"]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if urlparse(self.path).path in ("/", "/health"):
            self.send_response(200); self.end_headers()
            self.wfile.write(b"Dexter booking bot webhook is live. Meta callback path: /webhook")
            return
        q = parse_qs(urlparse(self.path).query)
        token = os.environ.get("WHATSAPP_VERIFY_TOKEN", "")
        if (q.get("hub.mode", [""])[0] == "subscribe"
                and token and q.get("hub.verify_token", [""])[0] == token):
            body = q.get("hub.challenge", [""])[0].encode()
            self.send_response(200); self.end_headers(); self.wfile.write(body)
        else:
            self.send_response(403); self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            payload = {}
        for phone, text in parse_messages(payload):
            reply = engine.handle(phone, text)
            if reply:
                send_whatsapp(phone, reply)
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    print(f"Webhook listening on :{port} (dry-run replies unless WHATSAPP_TOKEN+PHONE_NUMBER_ID set)")
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()
