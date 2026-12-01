"""Одна команда для Quest 2: python vr.py

1. Запускает сайт (main.py, демо-режим), если он ещё не запущен.
2. Скачивает cloudflared (один раз, ~20 МБ) и открывает защищённую https-ссылку на сайт:
   браузер шлема пускает в VR только по https.
3. Печатает адрес, который надо набрать в браузере Quest.

Нужен интернет на ноутбуке и на шлеме. Остановить: Ctrl+C (ссылка перестанет работать).
Пока окно открыто, сайт доступен любому, у кого есть эта случайная ссылка; пульт закрыт кодом смены.
"""
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(HERE, "tools", "bin")
PORT = 8000
REL = "https://github.com/cloudflare/cloudflared/releases/latest/download/"


def port_open(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def cloudflared_path():
    found = shutil.which("cloudflared")
    if found:
        return found
    sysname, arch = platform.system(), platform.machine().lower()
    arch = "arm64" if arch in ("arm64", "aarch64") else "amd64"
    if sysname == "Windows":
        name = f"cloudflared-windows-{arch}.exe"
    elif sysname == "Linux":
        name = f"cloudflared-linux-{arch}"
    else:
        sys.exit("На macOS поставьте cloudflared: brew install cloudflared — и запустите снова.")
    dst = os.path.join(BIN, name)
    if not os.path.exists(dst):
        os.makedirs(BIN, exist_ok=True)
        print("Скачиваю cloudflared (один раз, ~20 МБ)…", flush=True)
        urllib.request.urlretrieve(REL + name, dst + ".part")
        os.replace(dst + ".part", dst)
        if sysname != "Windows":
            os.chmod(dst, 0o755)
    return dst


def main():
    server = None
    if port_open(PORT):
        print(f"Сайт уже работает на http://127.0.0.1:{PORT}")
    else:
        print("Запускаю сайт (демо-режим, код смены 1120)…", flush=True)
        env = {**os.environ, "SAFETRIP_DEMO": os.environ.get("SAFETRIP_DEMO", "1")}
        server = subprocess.Popen([sys.executable, "main.py"], cwd=HERE, env=env)
        for _ in range(60):
            if port_open(PORT):
                break
            if server.poll() is not None:
                sys.exit("main.py завершился с ошибкой — смотрите сообщение выше (часто: pip install -r requirements.txt).")
            time.sleep(0.5)
        else:
            sys.exit("Сайт не поднялся за 30 с.")
    try:
        exe = cloudflared_path()
    except Exception as ex:  # noqa: BLE001
        if server:
            server.terminate()
        sys.exit(f"Не удалось скачать cloudflared ({ex}). Проверьте интернет или скачайте вручную: {REL}cloudflared-windows-amd64.exe в папку tools/bin.")
    tunnel = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--url", f"http://localhost:{PORT}"],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    url = None
    try:
        for line in tunnel.stdout:
            m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
            if m and not url:
                url = m.group(0)
                bar = "=" * 72
                print(f"\n{bar}\n  В браузере Quest наберите:\n\n    {url}/3d/?fps&place=bozzhyra\n")
                print("  Дальше: «Встать здесь» → кнопка «ENTER VR» внизу справа.")
                print(f"  Тузбаир: …/3d/?fps&place=tuzbair · Шеркала: …/3d/?fps&place=sherkala")
                print(f"  Остановить: Ctrl+C\n{bar}\n", flush=True)
        if not url:
            print("cloudflared не выдал ссылку — проверьте интернет и запустите снова.")
    except KeyboardInterrupt:
        pass
    finally:
        tunnel.terminate()
        if server:
            server.terminate()
        print("Ссылка закрыта.")


if __name__ == "__main__":
    main()
