# -*- coding: utf-8 -*-
"""
app.py — تشغيل بوت تصميم المواقع على سيرفر (Railway)
=====================================================
عملية واحدة فيها حاجتين:
1) سيرفر HTTP بيقدّم المواقع المولّدة على  /s/<slug>/
2) حلقة تليجرام (long polling) في ثريد منفصل

المتغيرات المطلوبة على Railway:
  TELEGRAM_BOT_TOKEN   (إجباري) توكن البوت من BotFather
  GEMINI_API_KEY       (إجباري) مفتاح Google AI Studio
  PUBLIC_BASE_URL      (اختياري) لينك الخدمة، زي https://mawqe3-production.up.railway.app
                       لو مش موجود بنستخدم RAILWAY_PUBLIC_DOMAIN
  DATA_DIR             (اختياري) مكان التخزين، الافتراضي /data (اعمل Volume عليه)
  PORT                 (بيحطه Railway لوحده)
"""

import os
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sitebot as bot  # noqa: E402

START = time.time()
FALLBACK_HTML = """<!DOCTYPE html><html lang="ar-EG" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>موقعك</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0d0b12;color:#f4efe9;
font-family:system-ui,-apple-system,'Segoe UI',sans-serif;text-align:center;padding:24px;line-height:1.9}
h1{font-size:clamp(26px,7vw,44px);margin:0 0 10px}p{color:#a99fa8;max-width:42ch}</style></head>
<body><div><h1>الصفحة مش موجودة</h1><p>اللينك غلط أو الموقع لسه بيتجهّز.</p></div></body></html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "Mawqe3/1.0"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="text/html; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=300")
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/health", "/healthz", "/up"):
            return self._send(200, "ok", "text/plain; charset=utf-8")
        if path == "/":
            return self._send(200, FALLBACK_HTML)
        # /s/<slug>/...  أو  /s/<slug>
        if path.startswith("/s/"):
            rel = path[3:].lstrip("/")
            if not rel or rel.endswith("/"):
                rel += "index.html"
            rel = rel.replace("..", "")
            full = os.path.normpath(os.path.join(bot.SITES_DIR, rel))
            if not full.startswith(os.path.abspath(bot.SITES_DIR)):
                return self._send(404, FALLBACK_HTML)
            if os.path.isfile(full):
                ext = os.path.splitext(full)[1].lower()
                ctype = {
                    ".html": "text/html; charset=utf-8",
                    ".css": "text/css; charset=utf-8",
                    ".js": "application/javascript; charset=utf-8",
                    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
                    ".webp": "image/webp", ".svg": "image/svg+xml", ".ico": "image/x-icon",
                    ".mp3": "audio/mpeg", ".mp4": "video/mp4", ".woff2": "font/woff2",
                    ".json": "application/json",
                }.get(ext, "application/octet-stream")
                with open(full, "rb") as f:
                    return self._send(200, f.read(), ctype)
        return self._send(404, FALLBACK_HTML)


def serve():
    port = int(os.environ.get("PORT", "8080"))
    httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    bot.log("http listening on :%d  (sites: %s)" % (port, bot.SITES_DIR))
    httpd.serve_forever()


def bot_loop():
    while True:
        try:
            cfg = bot.load_config()
            if not cfg.get("bot_token"):
                bot.log("no TELEGRAM_BOT_TOKEN yet — waiting 15s")
                time.sleep(15)
                continue
            bot.log("bot loop start")
            bot.cmd_run()
        except Exception as e:
            bot.log("bot loop crashed: %s\n%s" % (e, traceback.format_exc()))
        time.sleep(5)


if __name__ == "__main__":
    os.makedirs(bot.SITES_DIR, exist_ok=True)
    threading.Thread(target=serve, daemon=True).start()
    bot_loop()
