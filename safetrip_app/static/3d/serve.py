#!/usr/bin/env python3
"""Локальный сервер 3D-брифинга: http://localhost:8080  (без интернета).

MIME-типы задаются явно: на Windows реестр иногда отдаёт .js как text/plain,
и тогда браузер не запускает модули. Это частая причина пустого экрана.
Для Quest 2:  adb reverse tcp:8080 tcp:8080, затем в браузере шлема откройте http://localhost:8080
(WebXR разрешён только на localhost или HTTPS).
"""
import http.server
import os
import socketserver
import sys

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
os.chdir(os.path.dirname(os.path.abspath(__file__)))


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json",
                      ".geojson": "application/geo+json", ".png": "image/png", ".css": "text/css", ".woff2": "font/woff2", ".jpg": "image/jpeg", ".html": "text/html; charset=utf-8"}

    def log_message(self, *args):
        pass


socketserver.TCPServer.allow_reuse_address = True
with socketserver.ThreadingTCPServer(("127.0.0.1", PORT), Handler) as httpd:
    print(f"SafeTrip 3D: http://localhost:{PORT}   (Ctrl+C — остановить)")
    httpd.serve_forever()
