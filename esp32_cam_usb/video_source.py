"""Видеоисточники для person_finder: файл, RTSP/HTTP-поток или захват экрана.

Нужен, чтобы подать в детектор видео основной камеры DJI Mini 2, а не ESP32-CAM:
телефон с DJI Fly подключён к пульту, экран телефона зеркалится на ноутбук
(например, scrcpy), а мы читаем нужную область экрана.

Примеры (имена источников):
    file:flight.mp4          видеофайл (идёт в реальном времени, как поток)
    rtsp://host:8554/live    сетевой поток
    screen                   весь основной монитор
    screen:2                 монитор №2
Область экрана: --region left,top,width,height (см. --pick-region).

Проверка без детектора:
    python video_source.py file:flight.mp4 --probe
    python video_source.py screen --pick-region
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path
from typing import Iterator, Optional, Tuple

import numpy as np
from PIL import Image

Region = Tuple[int, int, int, int]  # left, top, width, height


def parse_region(text: Optional[str]) -> Optional[Region]:
    if not text:
        return None
    try:
        parts = [int(float(p)) for p in text.replace(" ", "").split(",")]
    except ValueError as exc:
        raise ValueError(f"Область должна быть left,top,width,height: {text!r}") from exc
    if len(parts) != 4 or parts[2] <= 0 or parts[3] <= 0:
        raise ValueError(f"Область должна быть left,top,width,height: {text!r}")
    return parts[0], parts[1], parts[2], parts[3]


def is_screen(spec: str) -> bool:
    return spec == "screen" or spec.startswith("screen:")


def _monitor_index(spec: str) -> int:
    if ":" in spec:
        try:
            return max(1, int(spec.split(":", 1)[1]))
        except ValueError:
            return 1
    return 1


def _screen_frames(spec: str, region: Optional[Region], target_fps: float) -> Iterator[Image.Image]:
    try:
        import mss
    except ImportError as exc:  # pragma: no cover - зависит от окружения
        raise RuntimeError("Для захвата экрана нужен пакет mss: pip install mss") from exc

    period = 1.0 / max(1.0, target_fps)
    with mss.mss() as sct:
        mon = sct.monitors[min(_monitor_index(spec), len(sct.monitors) - 1)]
        box = (
            {"left": region[0], "top": region[1], "width": region[2], "height": region[3]}
            if region
            else dict(mon)
        )
        next_t = time.monotonic()
        while True:
            shot = sct.grab(box)
            # mss отдаёт BGRA; в Pillow собираем RGB без лишних копий
            yield Image.frombuffer("RGB", shot.size, shot.bgra, "raw", "BGRX", 0, 1)
            next_t += period
            delay = next_t - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                next_t = time.monotonic()


def _capture_frames(spec: str, target_fps: float, loop: bool) -> Iterator[Image.Image]:
    import cv2

    path = spec[5:] if spec.startswith("file:") else spec
    is_file = spec.startswith("file:") or Path(path).exists()
    if is_file and not Path(path).exists():
        raise FileNotFoundError(f"Видеофайл не найден: {path}")

    while True:
        cap = cv2.VideoCapture(path)
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        if not cap.isOpened():
            cap.release()
            if is_file:
                raise RuntimeError(f"Не удалось открыть видеофайл: {path}")
            time.sleep(1.5)  # поток ещё не поднялся — пробуем снова
            continue

        src_fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
        period = 1.0 / (src_fps if 1.0 <= src_fps <= 120.0 else max(1.0, target_fps))
        next_t = time.monotonic()
        got_any = False
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            got_any = True
            yield Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
            if is_file:  # файл читаем в темпе реального времени, как живой поток
                next_t += period
                delay = next_t - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                else:
                    next_t = time.monotonic()
        cap.release()
        if is_file:
            if loop and got_any:
                continue
            return
        time.sleep(1.0)  # поток оборвался — переподключаемся


def open_frames(
    spec: str,
    region: Optional[Region] = None,
    target_fps: float = 10.0,
    loop: bool = False,
) -> Iterator[Image.Image]:
    """Бесконечный (для потоков) или конечный (для файла) генератор кадров RGB."""
    if is_screen(spec):
        return _screen_frames(spec, region, target_fps)
    return _capture_frames(spec, target_fps, loop)


def pick_region(spec: str = "screen") -> Optional[Region]:
    """Показывает снимок экрана; пользователь обводит видео мышью (Enter — принять)."""
    import cv2

    frame = next(_screen_frames(spec, None, 1.0))
    bgr = cv2.cvtColor(np.array(frame), cv2.COLOR_RGB2BGR)
    x, y, w, h = cv2.selectROI("Обведите ТОЛЬКО видео (без панелей), Enter - готово", bgr, showCrosshair=False)
    cv2.destroyAllWindows()
    return (int(x), int(y), int(w), int(h)) if w > 0 and h > 0 else None


def main() -> None:
    parser = argparse.ArgumentParser(description="Проверка видеоисточника для person_finder")
    parser.add_argument("source", help="file:путь | rtsp://... | screen[:N]")
    parser.add_argument("--region", default=None, help="left,top,width,height (для screen)")
    parser.add_argument("--fps", type=float, default=10.0)
    parser.add_argument("--probe", action="store_true", help="прочитать 30 кадров и вывести размер и fps")
    parser.add_argument("--pick-region", action="store_true", help="выбрать область экрана мышью")
    args = parser.parse_args()

    if args.pick_region:
        reg = pick_region(args.source if is_screen(args.source) else "screen")
        print(f"--region {reg[0]},{reg[1]},{reg[2]},{reg[3]}" if reg else "область не выбрана")
        return

    t0 = time.monotonic()
    n = 0
    size = None
    for img in open_frames(args.source, parse_region(args.region), args.fps):
        size = img.size
        n += 1
        if n >= 30:
            break
    dt = max(1e-6, time.monotonic() - t0)
    print(f"кадров: {n}, размер: {size}, скорость: {n / dt:.1f} к/с")


if __name__ == "__main__":
    main()
