"""Публикует сайт на Hugging Face Space (Docker) одной командой.

    pip install huggingface_hub
    set HF_TOKEN=hf_...            (Windows: set / PowerShell: $env:HF_TOKEN="hf_...")
    python tools/deploy_space.py --repo ВАШ_ЛОГИН/safetrip-mangystau

Токен нужен с правом Write. В git и в чат токен не кладём.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parent.parent          # safetrip_app/
REPO = APP.parent
SKIP_DIRS = {"__pycache__", ".pytest_cache", "out", "bin", "places", "region", "tiles", "node_modules", ".git", "dist"}
SKIP_SUFFIXES = {".pyc", ".part", ".tmp"}
SKIP_PATHS = {Path("data/local"), Path("static/3d/places"), Path("static/3d/region")}


def copy_tree(src: Path, dst: Path, rel_root: Path = Path(".")) -> None:
    for item in sorted(src.iterdir()):
        rel = rel_root / item.name
        if item.name in SKIP_DIRS and item.is_dir() and not (item.name == "tiles" and rel == Path("static/tiles")):
            continue
        if rel in SKIP_PATHS or item.suffix in SKIP_SUFFIXES:
            continue
        if item.is_dir():
            (dst / item.name).mkdir(parents=True, exist_ok=True)
            copy_tree(item, dst / item.name, rel)
        else:
            shutil.copy2(item, dst / item.name)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, help="логин/имя-space или просто имя (логин возьмём из токена)")
    ap.add_argument("--private", action="store_true")
    args = ap.parse_args()
    token = os.environ.get("HF_TOKEN", "").strip()
    if not token:
        sys.exit("Нет HF_TOKEN. Создайте токен (Settings → Access Tokens → Write) и задайте переменную окружения HF_TOKEN.")
    try:
        from huggingface_hub import HfApi
    except ImportError:
        sys.exit("Сначала: pip install huggingface_hub")

    stage = Path(tempfile.mkdtemp(prefix="safetrip_space_"))
    (stage / "safetrip_app").mkdir()
    copy_tree(APP, stage / "safetrip_app")
    # Тайлы карты: static/tiles берём (они нужны офлайн), остальные skip-каталоги не копируем.
    (stage / "esp32_cam_usb").mkdir()
    copy_tree(REPO / "esp32_cam_usb", stage / "esp32_cam_usb")
    shutil.copy2(APP / "space" / "Dockerfile", stage / "Dockerfile")
    shutil.copy2(APP / "space" / "README.md", stage / "README.md")
    shutil.rmtree(stage / "safetrip_app" / "space", ignore_errors=True)

    api = HfApi(token=token)
    if "/" not in args.repo:  # ник берём из токена
        args.repo = api.whoami()["name"] + "/" + args.repo
    api.create_repo(args.repo, repo_type="space", space_sdk="docker", private=args.private, exist_ok=True)
    api.upload_folder(folder_path=str(stage), repo_id=args.repo, repo_type="space",
                      commit_message="Deploy SafeTrip Mangystau")
    url = "https://huggingface.co/spaces/" + args.repo
    print("Загружено. Сборка идёт на стороне Hugging Face (5–15 минут).")
    print("Страница Space:", url)
    print("Прямая ссылка на сайт появится после сборки:", "https://" + args.repo.replace("/", "-").replace("_", "-").lower() + ".hf.space")
    shutil.rmtree(stage, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
