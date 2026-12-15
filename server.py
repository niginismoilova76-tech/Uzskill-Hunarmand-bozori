#!/usr/bin/env python3
"""Hunar Bozori MVP serveri. Faqat Python standart kutubxonasi kerak (3.9+).

    python server.py                 # http://127.0.0.1:8000
    python server.py --demo          # namunaviy ma'lumotlar bilan (taqdimot uchun)
    python server.py --host 0.0.0.0  # tarmoqdagi boshqa qurilmalar ham ochsin
"""
import argparse
import json
import os
import re
import sqlite3
import sys
import traceback
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from hb import api, db

STATIC = (Path(__file__).resolve().parent / "static").resolve()
MAX_BODY = 1_500_000
COOKIE = "hb_session"
FORCE_SECURE = os.environ.get("HB_SECURE_COOKIE") == "1"
TRUST_PROXY = os.environ.get("HB_TRUST_PROXY") == "1"

# Windows reyestridagi noto'g'ri MIME turlariga tayanmaslik uchun qat'iy ro'yxat
MIME = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
    ".jpg": "image/jpeg", ".ico": "image/x-icon", ".json": "application/json; charset=utf-8",
}
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                                "script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
}


class Handler(BaseHTTPRequestHandler):
    server_version = "HunarBozori/1.0"
    sys_version = ""

    def log_message(self, fmt, *args):
        sys.stdout.write("%s  %s\n" % (self.log_date_time_string(), fmt % args))

    do_GET = lambda self: self._route("GET")
    do_POST = lambda self: self._route("POST")
    do_PATCH = lambda self: self._route("PATCH")
    do_PUT = lambda self: self._route("PUT")
    do_DELETE = lambda self: self._route("DELETE")

    # ------------------------------------------------------------ yo'naltirish
    def _route(self, method):
        parts = urlsplit(self.path)
        path = unquote(parts.path)
        if path.startswith("/api/"):
            return self._api(method, path, parts.query)
        if method != "GET":
            return self._send_json(405, {"error": "Metod ruxsat etilmagan"})
        if path.startswith("/uploads/"):
            name = path[len("/uploads/"):]
            if not re.fullmatch(r"[0-9a-f]{32}\.jpg", name):
                return self._send_json(404, {"error": "Topilmadi"})
            return self._send_file(db.upload_dir() / name, cache="public, max-age=604800, immutable")
        if path == "/favicon.ico":
            self.send_response(204)
            self._common_headers()
            self.end_headers()
            return
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        target = (STATIC / rel).resolve()
        if STATIC not in target.parents or not target.is_file():
            return self._send_json(404, {"error": "Topilmadi"})
        return self._send_file(target, cache="no-cache")

    # ------------------------------------------------------------ API
    def _api(self, method, path, query):
        con = db.connect()
        try:
            token = self._cookie_token()
            body = {}
            if method != "GET":
                if self.headers.get("X-Requested-With") != "hb":
                    raise api.ApiError(403, "So'rov rad etildi")
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    raise api.ApiError(400, "Content-Length noto'g'ri")
                if length < 0 or length > MAX_BODY:
                    raise api.ApiError(413, "So'rov hajmi juda katta")
                raw = self.rfile.read(length) if length else b""
                if raw:
                    try:
                        body = json.loads(raw.decode("utf-8"))
                    except ValueError:
                        raise api.ApiError(400, "JSON noto'g'ri")
                    if not isinstance(body, dict):
                        raise api.ApiError(400, "JSON obyekt bo'lishi kerak")
            user = api.user_from_token(con, token)
            q = dict((k, v[0]) for k, v in parse_qs(query, keep_blank_values=True).items())
            ctx = api.Ctx(con, user, body, q, self._client_ip(), token)
            status, payload = api.dispatch(method, path, ctx)
            self._send_json(status, payload, ctx)
        except api.ApiError as e:
            self._send_json(e.status, {"error": e.message})
        except sqlite3.OperationalError as e:
            sys.stderr.write("DB band: %s\n" % e)
            self._send_json(503, {"error": "Baza band, qayta urinib ko'ring"})
        except Exception:
            traceback.print_exc()
            self._send_json(500, {"error": "Ichki xatolik"})
        finally:
            con.close()

    # ------------------------------------------------------------ yordamchilar
    def _client_ip(self):
        if TRUST_PROXY:
            fwd = self.headers.get("X-Forwarded-For")
            if fwd:
                return fwd.split(",")[0].strip()
        return self.client_address[0]

    def _is_https(self):
        return FORCE_SECURE or self.headers.get("X-Forwarded-Proto") == "https"

    def _cookie_token(self):
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        try:
            jar = SimpleCookie()
            jar.load(raw)
            return jar[COOKIE].value if COOKIE in jar else None
        except Exception:
            return None

    def _common_headers(self):
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)

    def _send_json(self, status, payload, ctx=None):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self._common_headers()
        if ctx is not None and ctx.set_token:
            c = "%s=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=%d" % (COOKIE, ctx.set_token, api.SESSION_SECONDS)
            self.send_header("Set-Cookie", c + ("; Secure" if self._is_https() else ""))
        elif ctx is not None and ctx.clear_token:
            c = "%s=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0" % COOKIE
            self.send_header("Set-Cookie", c + ("; Secure" if self._is_https() else ""))
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, path, cache):
        try:
            data = Path(path).read_bytes()
        except OSError:
            return self._send_json(404, {"error": "Topilmadi"})
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(Path(path).suffix.lower(), "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self._common_headers()
        self.end_headers()
        self.wfile.write(data)


def main():
    try:
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    except AttributeError:
        pass
    ap = argparse.ArgumentParser(description="Hunar Bozori MVP serveri")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    ap.add_argument("--demo", action="store_true", help="bo'sh bazaga namunaviy ma'lumotlarni yuklash")
    args = ap.parse_args()

    created = db.init(demo=args.demo)
    print("")
    print("Hunar Bozori ishga tushdi: http://%s:%d" % ("localhost" if args.host in ("127.0.0.1", "0.0.0.0") else args.host, args.port))
    print("Ma'lumotlar papkasi: %s" % db.data_dir())
    if created:
        phone, password = created
        print("")
        print("Administrator hisobi yaratildi.")
        print("  Telefon: %s" % phone)
        if password:
            print("  Parol:   %s" % password)
            if not args.demo:
                print("  (Parol faqat hozir ko'rsatiladi. Saqlab qo'ying.)")
    if args.demo:
        print("")
        print("DEMO rejimi: barcha namunaviy hisoblar paroli 'demo12345'.")
        print("  admin 998900000000 | agent 998901110001 | hunarmand 998902220001")
        print("  xaridor 998903330001 | firma 998904440001")
    print("")
    print("To'xtatish: Ctrl+C")
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nTo'xtatildi.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
