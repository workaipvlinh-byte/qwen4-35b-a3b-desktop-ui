"""Open the app from a laptop/phone (over Tailscale or the home network), password protected.

- Serves the same ui/ over HTTP plus a small shim: api.xxx() in the browser
  becomes POST /rpc/xxx to this computer.
- /v1/* is forwarded to llama-server (127.0.0.1), streaming included, so the other device never sees llama-server.
- Until signed in, only the password page is shown. Each device gets one try per second,
  and after 5 wrong passwords in a row that device is locked out for 30 s, doubling each time up to 15 minutes.
  More than 20 wrong passwords in a minute from all devices together pauses sign-in until that minute ends.
- Nothing goes out to the internet: only devices that can reach this port (same home network or Tailscale) can open it.
"""
import hashlib
import hmac
import http.client
import json
import mimetypes
import os
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import i18n
from i18n import L

# Không cho gọi từ xa: đổi cài đặt truy cập từ xa, khôi phục dữ liệu, mở hộp thoại trên máy chủ.
# Also blocked: every setup_* method (downloads, config changes) is for the PC itself.
BLOCKED = {"set_remote", "restore_data", "save_export", "backup_data", "get_remote"}

SHIM = """<script>
window.__REMOTE__ = true;
window.pywebview = { api: new Proxy({}, { get: (_, name) => async (...args) => {
  const r = await fetch('/rpc/' + name, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(args) });
  if (r.status === 401) { location.href = '/login'; return; }
  const j = await r.json(); if (j && j.__error) throw new Error(j.__error); return j;
} }) };
document.addEventListener('DOMContentLoaded', () => window.dispatchEvent(new Event('pywebviewready')));
</script>"""

LOGIN = """<!doctype html><html lang="%(lang)s"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>%(name)s</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b0d12;color:#e6e9ef;font:15px system-ui,sans-serif}
form{width:300px;display:flex;flex-direction:column;gap:12px}h1{font-size:20px;margin:0 0 6px}input,button{font:inherit;padding:11px 13px;border-radius:10px;border:1px solid #2a3140;background:#141922;color:inherit}
button{background:#7cc7ff;color:#08111c;font-weight:600;border:0;cursor:pointer}p{color:#ff8a8a;margin:0;min-height:20px;font-size:13px}</style></head>
<body><form method="post" action="/login"><h1>%(name)s</h1><input type="password" name="pw" placeholder="%(pw)s" autofocus>
<button>%(go)s</button><p>%(msg)s</p></form></body></html>"""


APP_NAME = "Your Local AI"  # set by app.py from config
MAX_FAILS = 5
GLOBAL_FAILS_PER_MIN = 20  # all devices together; stops guessing spread over many addresses


def _esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def login_page(msg=""):
    """The password page, in the current app language."""
    return (LOGIN % {"lang": i18n.get_lang(), "name": _esc(APP_NAME), "pw": L("Mật khẩu", "Password"), "go": L("Vào", "Sign in"),
                     "msg": msg}).encode("utf-8")


def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), 200_000).hex()
    return salt, h


def local_addresses():
    """Các địa chỉ máy này để gõ từ máy khác. 100.x là Tailscale, 192.168.x là mạng nhà."""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # không gửi gì, chỉ để hỏi card mạng chính
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    ips.discard("127.0.0.1")
    return sorted(ips, key=lambda x: (not x.startswith("100."), x))


class RemoteServer:
    def __init__(self, api, ui_dir, llama_port):
        self.api, self.ui_dir, self.llama_port = api, ui_dir, llama_port
        self.httpd = None
        self.sessions = {}
        self.salt = self.hash = None
        self._login_lock = threading.Lock()
        self._fails = {}  # client address -> [wrong attempts in a row, locked until]
        self._recent = []  # times of wrong attempts in the last minute, from any device

    @property
    def running(self):
        return self.httpd is not None

    def start(self, port, salt, pw_hash):
        self.stop()
        self.salt, self.hash = salt, pw_hash
        srv = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _send(self, code, body=b"", ctype="text/plain; charset=utf-8", headers=None):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def _authed(self):
                for part in (self.headers.get("Cookie") or "").split(";"):
                    k, _, v = part.strip().partition("=")
                    if k == "tt" and srv.sessions.get(v, 0) > time.time():
                        return True
                return False

            def _body(self):
                n = int(self.headers.get("Content-Length") or 0)
                return self.rfile.read(n) if n else b""

            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/login":
                    return self._send(200, login_page(), "text/html; charset=utf-8")
                if not self._authed():
                    return self._send(302, b"", headers={"Location": "/login"})
                if path.startswith("/v1/") or path in ("/health", "/props"):
                    return self._proxy("GET", b"")
                rel = "index.html" if path in ("/", "") else path.lstrip("/")
                full = os.path.normpath(os.path.join(srv.ui_dir, rel))
                if not full.startswith(os.path.normpath(srv.ui_dir)) or not os.path.isfile(full):
                    return self._send(404, b"not found")
                data = open(full, "rb").read()
                if rel == "index.html":
                    data = data.replace(b"<head>", b"<head>" + SHIM.encode("utf-8"), 1)
                ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
                if ctype.startswith("text/") or ctype.endswith("javascript"):
                    ctype += "; charset=utf-8"
                self._send(200, data, ctype)

            def do_POST(self):
                path = self.path.split("?")[0]
                if path == "/login":
                    pw = parse_qs(self._body().decode("utf-8", "replace")).get("pw", [""])[0]
                    ip = self.client_address[0]
                    with srv._login_lock:  # per device: one attempt at a time, lockout after repeated failures
                        now = time.time()
                        srv._recent = [t for t in srv._recent if now - t < 60]
                        if len(srv._fails) > 1000:  # forget devices whose lockout has ended
                            srv._fails = {k: v for k, v in srv._fails.items() if v[1] > now}
                        rec = srv._fails.setdefault(ip, [0, 0.0])
                        wait = rec[1] - now
                        if len(srv._recent) >= GLOBAL_FAILS_PER_MIN:
                            wait = max(wait, 60 - (now - srv._recent[0]))
                        if wait <= 0:
                            ok = srv.hash and hmac.compare_digest(hash_pw(pw, srv.salt)[1], srv.hash)
                            if ok:
                                srv._fails.pop(ip, None)
                            else:
                                rec[0] += 1
                                srv._recent.append(time.time())
                                if rec[0] >= MAX_FAILS:
                                    rec[1] = time.time() + min(900, 30 * 2 ** (rec[0] - MAX_FAILS))
                                rec[1] = max(rec[1], time.time() + 1)  # at least 1 s between tries from this device
                    if wait > 0:
                        return self._send(429, login_page(L(f"Nhập sai nhiều lần. Thử lại sau {int(wait) + 1} giây",
                                                            f"Too many wrong passwords. Try again in {int(wait) + 1} s")),
                                          "text/html; charset=utf-8")
                    if not ok:
                        time.sleep(1)  # outside the lock, so one device can't stall the others
                        return self._send(200, login_page(L("Sai mật khẩu", "Wrong password")), "text/html; charset=utf-8")
                    tok = secrets.token_urlsafe(24)
                    srv.sessions[tok] = time.time() + 30 * 86400
                    return self._send(302, b"", headers={
                        "Location": "/", "Set-Cookie": f"tt={tok}; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000"})
                if not self._authed():
                    return self._send(401, b"{}", "application/json")
                if path.startswith("/rpc/"):
                    name = path[5:]
                    if name.startswith(("_", "setup_")) or name in BLOCKED or not callable(getattr(srv.api, name, None)):
                        return self._send(403, json.dumps({"__error": L("Không dùng được từ xa", "Not available remotely")}).encode(), "application/json")
                    try:
                        args = json.loads(self._body() or b"[]")
                        res = getattr(srv.api, name)(*args)
                        body = json.dumps(res, ensure_ascii=False, default=str).encode("utf-8")
                    except Exception as e:
                        body = json.dumps({"__error": str(e)}, ensure_ascii=False).encode("utf-8")
                    return self._send(200, body, "application/json; charset=utf-8")
                if path.startswith("/v1/"):
                    return self._proxy("POST", self._body())
                self._send(404, b"not found")

            def _proxy(self, method, body):
                """Chuyển tiếp sang llama-server, stream từng mẩu về trình duyệt."""
                try:
                    c = http.client.HTTPConnection("127.0.0.1", srv.llama_port, timeout=900)
                    c.request(method, self.path, body=body or None,
                              headers={"Content-Type": self.headers.get("Content-Type", "application/json")})
                    r = c.getresponse()
                    self.send_response(r.status)
                    self.send_header("Content-Type", r.getheader("Content-Type", "application/json"))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    while True:
                        chunk = r.read1(8192) if hasattr(r, "read1") else r.read(8192)
                        if not chunk:
                            break
                        self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                        self.wfile.flush()
                    self.wfile.write(b"0\r\n\r\n")
                    c.close()
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except Exception as e:
                    try:
                        self._send(502, L(f"Model chưa chạy: {e}", f"The model isn't running: {e}").encode("utf-8"))
                    except Exception:
                        pass

        self.httpd = ThreadingHTTPServer(("0.0.0.0", int(port)), H)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        if self.httpd:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except Exception:
                pass
        self.httpd = None
        self.sessions.clear()
