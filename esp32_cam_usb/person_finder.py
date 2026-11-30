from __future__ import annotations

import argparse
import base64
import io
import json
import os
import queue
import struct
import threading
import time
import tkinter as tk
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import ttk
from typing import List, Optional, Tuple

import cv2
import numpy as np
import serial
import serial.tools.list_ports
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageTk
from ultralytics import YOLO

from ai_matcher import MatchResult, evaluate_person
from core import (
    ACTIVE_CELLS_FILE,
    CANDIDATES_FILE,
    CANDIDATE_QUEUE_SIZE,
    DEDUP_WINDOW_S,
    DEFAULT_AI_COOLDOWN_S,
    DedupWindow,
    LatestQueue,
    append_jsonl,
    atomic_write_json,
    build_candidate_record,
    classify_loc_kind,
    incident_uid_from,
    is_offline_provider,
    iso_utc,
    make_uid,
    mission_target_coords,
    read_current_cell,
    read_json_file,
    redact,
)
from notifier import detect_approx_gps, send_match_alert

MAGIC = b"\xAA\x55\xDE\xAD"
BASE_DIR = Path(__file__).parent
ENV_FILE = BASE_DIR / ".env"
CAPTURES_DIR = BASE_DIR / "captures"
MATCHES_DIR = BASE_DIR / "matches"
YOLO_WEIGHTS = BASE_DIR / "yolo11n.pt"
ACTIVE_MISSION_FILE = BASE_DIR / "active_mission.json"
TELEMETRY_FILE = BASE_DIR / "drone_telemetry.json"


def find_ch340_port() -> str:
    ports = list(serial.tools.list_ports.comports())
    for p in ports:
        desc = f"{p.description} {p.hwid}".upper()
        if "CH340" in desc or "1A86:7523" in desc:
            return p.device
    if ports:
        return ports[0].device
    raise RuntimeError("COM-порт не найден. Проверьте USB-подключение ESP32-CAM.")


def open_serial(port: str, baud: int) -> serial.Serial:
    ser = serial.Serial()
    ser.port = port
    ser.baudrate = baud
    ser.timeout = 0.5
    ser.dtr = False
    ser.rts = True
    ser.open()
    time.sleep(0.12)
    ser.rts = False
    time.sleep(0.25)
    ser.reset_input_buffer()
    return ser


def save_env_values(values: dict[str, str]) -> None:
    lines = [f"{k}={v}" for k, v in values.items()]
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    for k, v in values.items():
        os.environ[k] = v


class PersonFinderApp:
    def __init__(
        self,
        port: str,
        baud: int,
        initial_query: str = "человек в красной куртке",
        source: str = "serial",
        region: Optional[Tuple[int, int, int, int]] = None,
        imgsz: Optional[int] = None,
        conf: float = 0.45,
        target_fps: float = 10.0,
        loop: bool = False,
        ai_cooldown: float = DEFAULT_AI_COOLDOWN_S,
    ) -> None:
        load_dotenv(ENV_FILE)
        CAPTURES_DIR.mkdir(parents=True, exist_ok=True)
        MATCHES_DIR.mkdir(parents=True, exist_ok=True)

        self.port = port
        self.baud = baud
        # Источник кадров: "serial" (ESP32-CAM по кабелю, как раньше) или видео основной
        # камеры DJI: file:..., rtsp://..., screen (зеркало экрана телефона с DJI Fly).
        self.source = source
        self.use_serial = source == "serial"
        self.region = region
        self.target_fps = target_fps
        self.loop_video = loop
        self.conf = conf
        # Люди с DJI-камеры мелкие (десятки пикселей), поэтому нужен больший вход детектора.
        self.imgsz = imgsz if imgsz else (320 if self.use_serial else 960)
        self.rotation = 0
        self.running = True
        self.search_active = True
        # Пауза между отправками кандидатов в ИИ. Было 3.5 с: человек в кадре ~1.8 с, его пропускали.
        self.cooldown_sec = ai_cooldown
        self.last_ai_dispatch = 0.0
        self.ai_busy = False

        self.lock = threading.Lock()
        self.latest_img: Optional[Image.Image] = None
        self.latest_boxes: List[Tuple[int, int, int, int, float]] = []
        self.match_highlight_until = 0.0
        self.last_match_maps_url: Optional[str] = None
        self.fps = 0.0
        self.latest_kb = 0.0
        self.serial_error: Optional[str] = None

        # До 3 кандидатов; новый вытесняет самый старый (раньше maxsize=1 терял людей).
        self.ai_queue: LatestQueue = LatestQueue(CANDIDATE_QUEUE_SIZE)
        self.match_dedup = DedupWindow(DEDUP_WINDOW_S)      # одна находка на ячейку за 60 с
        self.candidate_dedup = DedupWindow(10.0)            # журнал офлайн-кандидатов не спамим
        self.mission_target: Optional[Tuple[float, float]] = None
        self.ui_events: queue.Queue = queue.Queue()

        lat, lon, gps_src = detect_approx_gps()
        self.ip_coords: Tuple[float, float] = (lat, lon)

        self.root = tk.Tk()
        self.root.title(f"AI Person Finder ({port if self.use_serial else source})")
        self.root.configure(bg="#111317")
        self.root.geometry("1160x700")
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(500, lambda: self.root.attributes("-topmost", False))

        self._build_ui(initial_query, lat, lon, gps_src)
        self.current_query: str = self.query_var.get().strip()
        self.current_coords: Tuple[float, float] = self._parse_coords()
        self.active_mission_id: Optional[int] = None
        self._last_mission_sig: str = ""
        self._last_telemetry_ts: float = 0.0
        self.current_gemini_key: str = self.gemini_key_var.get().strip()
        self.current_openai_key: str = self.openai_key_var.get().strip()
        self.current_mode: str = self.mode_var.get()
        self.current_tg_token: str = self.tg_token_var.get().strip()
        self.current_tg_chat: str = self.tg_chat_var.get().strip()
        self.current_webhook: str = self.webhook_var.get().strip()

        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.bind("r", lambda _e: self.rotate())
        self.root.bind("R", lambda _e: self.rotate())
        self.root.bind("<Escape>", lambda _e: self.close())

        self._log("Загрузка YOLO11n (детектор людей)...")
        self.yolo_model: Optional[YOLO] = None

        threading.Thread(target=self._serial_loop if self.use_serial else self._video_loop, daemon=True).start()
        threading.Thread(target=self._yolo_loop, daemon=True).start()
        threading.Thread(target=self._ai_loop, daemon=True).start()
        threading.Thread(target=self._mission_sync_loop, daemon=True).start()

        self.root.after(25, self._update_ui)

    def _build_ui(self, initial_query: str, lat: float, lon: float, gps_src: str) -> None:
        main = tk.Frame(self.root, bg="#111317")
        main.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        # Left column: video + alert bar
        left = tk.Frame(main, bg="#111317")
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 8))

        top_bar = tk.Frame(left, bg="#1b1f27", pady=6, padx=10)
        top_bar.pack(fill=tk.X)

        self.status_var = tk.StringVar(value=f"Подключение к {self.port}...")
        tk.Label(
            top_bar,
            textvariable=self.status_var,
            fg="#4ade80",
            bg="#1b1f27",
            font=("Segoe UI", 10, "bold"),
        ).pack(side=tk.LEFT)

        tk.Button(
            top_bar, text="Фото", command=self.save_manual_snapshot, bg="#2c3340", fg="white", relief=tk.FLAT, padx=8
        ).pack(side=tk.RIGHT, padx=(6, 0))
        tk.Button(
            top_bar, text="Повернуть (R)", command=self.rotate, bg="#2c3340", fg="white", relief=tk.FLAT, padx=8
        ).pack(side=tk.RIGHT, padx=(6, 0))
        self.pause_btn = tk.Button(
            top_bar, text="Поиск: ВКЛ", command=self.toggle_search, bg="#15803d", fg="white", relief=tk.FLAT, padx=10
        )
        self.pause_btn.pack(side=tk.RIGHT)

        self.video_label = tk.Label(left, bg="#0b0d10")
        self.video_label.pack(fill=tk.BOTH, expand=True, pady=(6, 6))
        self._photo: Optional[ImageTk.PhotoImage] = None

        # Match alert banner
        self.alert_frame = tk.Frame(left, bg="#1b1f27", pady=8, padx=10)
        self.alert_frame.pack(fill=tk.X)
        self.alert_var = tk.StringVar(value="Ожидание обнаружения человека по описанию...")
        self.alert_label = tk.Label(
            self.alert_frame,
            textvariable=self.alert_var,
            fg="#cbd5e1",
            bg="#1b1f27",
            font=("Segoe UI", 10, "bold"),
            anchor="w",
            justify=tk.LEFT,
        )
        self.alert_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.map_btn = tk.Button(
            self.alert_frame,
            text="Открыть на карте",
            command=self.open_last_map,
            bg="#2563eb",
            fg="white",
            relief=tk.FLAT,
            padx=10,
            state=tk.DISABLED,
        )
        self.map_btn.pack(side=tk.RIGHT)

        # Right column: search controls, settings, preview, log
        right = tk.Frame(main, bg="#181c24", width=390, padx=10, pady=10)
        right.pack(side=tk.RIGHT, fill=tk.Y)
        right.pack_propagate(False)

        tk.Label(
            right,
            text="Кого ищем (описание для ИИ):",
            fg="#f8fafc",
            bg="#181c24",
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w")

        q_row = tk.Frame(right, bg="#181c24")
        q_row.pack(fill=tk.X, pady=(4, 10))
        self.query_var = tk.StringVar(value=initial_query)
        tk.Entry(
            q_row,
            textvariable=self.query_var,
            bg="#0f1218",
            fg="#ffffff",
            insertbackground="#ffffff",
            relief=tk.FLAT,
            font=("Segoe UI", 10),
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=5, padx=(0, 6))
        tk.Button(
            q_row, text="Искать", command=self.apply_query, bg="#2563eb", fg="white", relief=tk.FLAT, padx=10, pady=4
        ).pack(side=tk.RIGHT)

        # Settings block
        cfg = tk.LabelFrame(
            right,
            text=" Настройки ИИ, GPS и Telegram ",
            fg="#94a3b8",
            bg="#181c24",
            font=("Segoe UI", 9, "bold"),
            padx=8,
            pady=6,
        )
        cfg.pack(fill=tk.X, pady=(0, 8))

        def add_row(label: str, var: tk.StringVar, show: str = "") -> None:
            row = tk.Frame(cfg, bg="#181c24")
            row.pack(fill=tk.X, pady=2)
            tk.Label(row, text=label, width=14, anchor="w", fg="#cbd5e1", bg="#181c24", font=("Segoe UI", 9)).pack(
                side=tk.LEFT
            )
            tk.Entry(
                row,
                textvariable=var,
                show=show,
                bg="#0f1218",
                fg="#ffffff",
                insertbackground="#ffffff",
                relief=tk.FLAT,
                font=("Segoe UI", 9),
            ).pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=2)

        mode_row = tk.Frame(cfg, bg="#181c24")
        mode_row.pack(fill=tk.X, pady=2)
        tk.Label(mode_row, text="ИИ режим:", width=14, anchor="w", fg="#cbd5e1", bg="#181c24", font=("Segoe UI", 9)).pack(
            side=tk.LEFT
        )
        self.mode_var = tk.StringVar(value="auto")
        ttk.Combobox(
            mode_row,
            textvariable=self.mode_var,
            values=["auto", "gemini", "openai", "offline"],
            state="readonly",
            width=16,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.gemini_key_var = tk.StringVar(value=os.getenv("GEMINI_API_KEY", ""))
        self.openai_key_var = tk.StringVar(value=os.getenv("OPENAI_API_KEY", ""))
        self.coords_var = tk.StringVar(value=f"{lat:.6f}, {lon:.6f}")
        self.tg_token_var = tk.StringVar(value=os.getenv("TELEGRAM_BOT_TOKEN", ""))
        self.tg_chat_var = tk.StringVar(value=os.getenv("TELEGRAM_CHAT_ID", ""))
        self.webhook_var = tk.StringVar(value=os.getenv("WEBHOOK_URL", ""))

        add_row("Gemini API Key:", self.gemini_key_var, show="*")
        add_row("OpenAI API Key:", self.openai_key_var, show="*")
        add_row(f"GPS ({gps_src}):", self.coords_var)
        add_row("TG Bot Token:", self.tg_token_var, show="*")
        add_row("TG Chat ID:", self.tg_chat_var)
        add_row("Webhook URL:", self.webhook_var)

        tk.Button(
            cfg,
            text="Сохранить настройки (.env)",
            command=self.save_settings,
            bg="#334155",
            fg="white",
            relief=tk.FLAT,
            pady=3,
        ).pack(fill=tk.X, pady=(6, 0))

        # Preview of last captured person
        tk.Label(
            right,
            text="Последний замеченный человек:",
            fg="#cbd5e1",
            bg="#181c24",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w")
        self.crop_preview = tk.Label(right, bg="#0f1218", height=110)
        self.crop_preview.pack(fill=tk.X, pady=(4, 8))
        self._crop_photo: Optional[ImageTk.PhotoImage] = None

        # Event log
        tk.Label(right, text="Журнал обнаружений:", fg="#cbd5e1", bg="#181c24", font=("Segoe UI", 9, "bold")).pack(
            anchor="w"
        )
        self.log_text = tk.Text(
            right,
            bg="#0f1218",
            fg="#e2e8f0",
            font=("Consolas", 8),
            relief=tk.FLAT,
            wrap=tk.WORD,
            state=tk.DISABLED,
        )
        self.log_text.pack(fill=tk.BOTH, expand=True, pady=(4, 0))

    def _log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.ui_events.put(("log", f"[{ts}] {msg}"))

    def rotate(self) -> None:
        self.rotation = (self.rotation + 90) % 360

    def toggle_search(self) -> None:
        self.search_active = not self.search_active
        if self.search_active:
            self.pause_btn.configure(text="Поиск: ВКЛ", bg="#15803d")
            self._log(f"Поиск возобновлён: «{self.query_var.get().strip()}»")
        else:
            self.pause_btn.configure(text="Поиск: ПАУЗА", bg="#991b1b")
            self._log("Поиск поставлен на паузу.")

    def apply_query(self) -> None:
        q = self.query_var.get().strip()
        if not q:
            return
        self.current_query = q
        self.search_active = True
        self.pause_btn.configure(text="Поиск: ВКЛ", bg="#15803d")
        self.last_ai_dispatch = 0.0
        self._log(f"Новое описание для поиска: «{q}»")

    def save_settings(self) -> None:
        save_env_values(
            {
                "GEMINI_API_KEY": self.gemini_key_var.get().strip(),
                "OPENAI_API_KEY": self.openai_key_var.get().strip(),
                "TELEGRAM_BOT_TOKEN": self.tg_token_var.get().strip(),
                "TELEGRAM_CHAT_ID": self.tg_chat_var.get().strip(),
                "WEBHOOK_URL": self.webhook_var.get().strip(),
            }
        )
        self._log("Настройки сохранены в esp32_cam_usb/.env")

    def _parse_coords(self) -> Tuple[float, float]:
        raw = self.coords_var.get().strip().replace(";", ",")
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        if len(parts) >= 2:
            try:
                return float(parts[0]), float(parts[1])
            except ValueError:
                pass
        return 43.238949, 76.889709

    def save_manual_snapshot(self) -> None:
        with self.lock:
            img = self.latest_img.copy() if self.latest_img is not None else None
        if img is None:
            return
        if self.rotation:
            img = img.rotate(-self.rotation, expand=True)
        out = CAPTURES_DIR / f"manual_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
        img.save(out, quality=92)
        self._log(f"Снимок сохранён: {out.name}")

    def open_last_map(self) -> None:
        if self.last_match_maps_url:
            webbrowser.open(self.last_match_maps_url)

    def _serial_loop(self) -> None:
        while self.running:
            ser: Optional[serial.Serial] = None
            try:
                ser = open_serial(self.port, self.baud)
                self.serial_error = None
                self._log(f"Камера подключена ({self.port} @ {self.baud})")
                buf = bytearray()
                frame_count = 0
                fps_t0 = time.monotonic()

                while self.running:
                    chunk = ser.read(ser.in_waiting or 4096)
                    if chunk:
                        buf.extend(chunk)
                        if b"CAM_INIT_FAILED" in buf:
                            self.serial_error = "ESP32: CAM_INIT_FAILED"
                            buf.clear()
                            continue

                    while True:
                        idx = buf.find(MAGIC)
                        if idx == -1:
                            if len(buf) > 4:
                                del buf[:-3]
                            break
                        if idx > 0:
                            del buf[:idx]
                        if len(buf) < 8:
                            break

                        frame_len = struct.unpack_from("<I", buf, 4)[0]
                        if frame_len == 0 or frame_len > 250_000:
                            del buf[:4]
                            continue
                        if len(buf) < 8 + frame_len:
                            break

                        jpg_bytes = bytes(buf[8 : 8 + frame_len])
                        del buf[: 8 + frame_len]

                        try:
                            img = Image.open(io.BytesIO(jpg_bytes))
                            img.load()
                        except Exception:
                            continue

                        frame_count += 1
                        now = time.monotonic()
                        if now - fps_t0 >= 0.5:
                            fps_val = frame_count / (now - fps_t0)
                            frame_count = 0
                            fps_t0 = now
                        else:
                            fps_val = None

                        with self.lock:
                            self.latest_img = img
                            self.latest_kb = frame_len / 1024.0
                            if fps_val is not None:
                                self.fps = fps_val
            except Exception as exc:
                self.serial_error = f"Ошибка {self.port}: {exc}"
                time.sleep(1.5)
            finally:
                if ser is not None:
                    try:
                        ser.close()
                    except Exception:
                        pass

    def _video_loop(self) -> None:
        """Кадры из файла/потока/экрана (видео камеры DJI) вместо ESP32 по кабелю."""
        from video_source import open_frames

        while self.running:
            try:
                self.serial_error = None
                self._log(f"Источник видео: {self.source}")
                frame_count = 0
                fps_t0 = time.monotonic()
                for img in open_frames(self.source, self.region, self.target_fps, self.loop_video):
                    if not self.running:
                        return
                    frame_count += 1
                    now = time.monotonic()
                    fps_val = None
                    if now - fps_t0 >= 0.5:
                        fps_val = frame_count / (now - fps_t0)
                        frame_count = 0
                        fps_t0 = now
                    with self.lock:
                        self.latest_img = img
                        if fps_val is not None:
                            self.fps = fps_val
                if not self.loop_video:
                    self._log("Видео закончилось.")
                    return
            except Exception as exc:
                self.serial_error = f"Источник {self.source}: {exc}"
                time.sleep(1.5)

    def _yolo_loop(self) -> None:
        try:
            self.yolo_model = YOLO(str(YOLO_WEIGHTS))
            self._log("YOLO11n готов — отслеживаю людей в кадре.")
        except Exception as exc:
            self._log(f"Ошибка загрузки YOLO: {exc}")
            return

        while self.running:
            with self.lock:
                img = self.latest_img.copy() if self.latest_img is not None else None
                rot = self.rotation

            if img is None:
                time.sleep(0.05)
                continue

            if rot:
                img = img.rotate(-rot, expand=True)

            bgr = cv2.cvtColor(np.array(img.convert("RGB")), cv2.COLOR_RGB2BGR)
            results = self.yolo_model.predict(bgr, classes=[0], conf=self.conf, imgsz=self.imgsz, verbose=False)

            boxes: List[Tuple[int, int, int, int, float]] = []
            if results and len(results[0].boxes) > 0:
                for b in results[0].boxes:
                    x1, y1, x2, y2 = [int(v) for v in b.xyxy[0].tolist()]
                    conf = float(b.conf[0])
                    boxes.append((x1, y1, x2, y2, conf))

            with self.lock:
                self.latest_boxes = boxes

            now = time.monotonic()
            if (
                boxes
                and self.search_active
                and (now - self.last_ai_dispatch) >= self.cooldown_sec
                and self.current_query
            ):
                # Pick largest / highest-confidence person box
                best = max(boxes, key=lambda item: (item[2] - item[0]) * (item[3] - item[1]) * item[4])
                x1, y1, x2, y2, conf = best
                w, h = img.size
                pad_x = int((x2 - x1) * 0.12)
                pad_y = int((y2 - y1) * 0.10)
                cx1, cy1 = max(0, x1 - pad_x), max(0, y1 - pad_y)
                cx2, cy2 = min(w, x2 + pad_x), min(h, y2 + pad_y)
                crop = img.crop((cx1, cy1, cx2, cy2))
                if not self.use_serial and crop.height < 160:
                    k = 160 / max(1, crop.height)
                    crop = crop.resize((max(1, int(crop.width * k)), 160), Image.LANCZOS)

                ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                cap_path = CAPTURES_DIR / f"person_{ts}.jpg"
                img.save(cap_path, quality=90)

                self.last_ai_dispatch = now
                self.ui_events.put(("crop", crop))
                self._log(f"YOLO заметил человека ({conf * 100:.0f}%), сфоткал -> отправка в ИИ...")

                # Ячейка и время фиксируются в момент кадра, а не после ответа ИИ (он идёт до 20 с).
                cell = read_current_cell(ACTIVE_CELLS_FILE)
                candidate = {
                    "crop": crop,
                    "frame": img,
                    "bbox": (x1, y1, x2, y2),
                    "cap_path": cap_path,
                    "yolo_conf": conf,
                    "detected_at": iso_utc(),
                    "cell_id": cell["cell_id"] if cell else None,
                    "cell_marked_at": cell["marked_at"] if cell else None,
                    "coords": self.current_coords,
                }
                evicted = self.ai_queue.put(candidate)
                if evicted is not None:
                    self._log("Очередь проверки полна: самый старый кандидат вытеснен свежим.")

            time.sleep(0.03)

    def _ai_loop(self) -> None:
        while self.running:
            try:
                cand = self.ai_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            crop, full_frame, bbox, cap_path = cand["crop"], cand["frame"], cand["bbox"], cand["cap_path"]

            self.ai_busy = True
            try:
                desc = self.current_query
                res: MatchResult = evaluate_person(
                    person_crop=crop,
                    full_frame=full_frame,
                    description=desc,
                    gemini_key=self.current_gemini_key,
                    openai_key=self.current_openai_key,
                    mode=self.current_mode,
                )

                mission = read_json_file(ACTIVE_MISSION_FILE)
                incident_uid = incident_uid_from(mission, read_json_file(ACTIVE_CELLS_FILE))
                cell_id, cell_marked_at = cand["cell_id"], cand["cell_marked_at"]

                if res.matched and self.match_dedup.check_and_mark(cell_id, desc, time.monotonic()):
                    self._log(f"Повтор находки в ячейке {cell_id or '-'} (окно {DEDUP_WINDOW_S:.0f} с): запись пропущена.")
                elif res.matched:
                    lat, lon = cand["coords"]
                    uid = make_uid()
                    loc_kind = classify_loc_kind(cell_id, (lat, lon), self.mission_target, self.ip_coords)
                    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                    match_photo = MATCHES_DIR / f"MATCH_{ts}.jpg"
                    annotated = full_frame.copy()
                    draw = ImageDraw.Draw(annotated)
                    x1, y1, x2, y2 = bbox
                    draw.rectangle([x1, y1, x2, y2], outline="#ef4444", width=4)
                    annotated.save(match_photo, quality=92)

                    # До отправки: фоновая доставка может закончиться раньше и ей нужен match_uid в файле задания.
                    self._update_mission_file(
                        {
                            "status": "matched",
                            "matched_at": iso_utc(),
                            "match_confidence": res.confidence,
                            "match_reason": res.reason,
                            "match_uid": uid,
                            "match_cell_id": cell_id,
                            "neon_match_id": None,
                        }
                    )

                    alert = send_match_alert(
                        description=desc,
                        confidence=res.confidence,
                        reason=res.reason,
                        provider=res.provider,
                        lat=lat,
                        lon=lon,
                        bbox=bbox,
                        photo_path=match_photo,
                        telegram_token=self.current_tg_token,
                        telegram_chat_id=self.current_tg_chat,
                        webhook_url=self.current_webhook,
                        uid=uid,
                        detected_at=cand["detected_at"],
                        incident_uid=incident_uid,
                        cell_id=cell_id,
                        cell_marked_at=cell_marked_at,
                        loc_kind=loc_kind,
                        on_done=self._on_delivery_done,
                    )
                    self.match_highlight_until = time.monotonic() + 5.0
                    self.ui_events.put(("match", (res, alert)))
                else:
                    self._log(f"[{res.provider}] Не совпал ({res.confidence}%): {res.reason}")
                    # Офлайн-сопоставление по цвету теряет людей (нет цвета в описании, другое освещение):
                    # YOLO-кандидата не выбрасываем, а пишем в candidates.jsonl для проверки оператором.
                    if is_offline_provider(res.provider) and not self.candidate_dedup.check_and_mark(
                        cell_id, desc, time.monotonic()
                    ):
                        append_jsonl(
                            CANDIDATES_FILE,
                            build_candidate_record(
                                detected_at=cand["detected_at"],
                                description=desc,
                                yolo_conf=cand["yolo_conf"],
                                bbox=bbox,
                                photo_path=cap_path,
                                provider=res.provider,
                                ai_confidence=res.confidence,
                                reason=res.reason,
                                cell_id=cell_id,
                                cell_marked_at=cell_marked_at,
                                incident_uid=incident_uid,
                            ),
                        )
                        self._log(f"Кандидат записан в {CANDIDATES_FILE.name} (офлайн, без отправки в Neon).")
            except Exception as exc:
                self._log(f"Ошибка ИИ: {redact(exc, (self.current_gemini_key, self.current_openai_key))}")
            finally:
                self.ai_busy = False

    def _update_mission_file(self, fields: dict) -> None:
        """Читает-меняет-пишет active_mission.json атомарно, сохраняя чужие поля."""
        try:
            m = read_json_file(ACTIVE_MISSION_FILE)
            if not isinstance(m, dict):
                return
            m.update(fields)
            atomic_write_json(ACTIVE_MISSION_FILE, m)
        except Exception:
            pass

    def _on_delivery_done(self, rec: dict) -> None:
        """Вызывается из фоновой нити доставки: когда Neon ответил, дописываем neon_match_id в задание."""
        if rec.get("neon_id") is None:
            return
        m = read_json_file(ACTIVE_MISSION_FILE)
        if isinstance(m, dict) and m.get("match_uid") == rec.get("uid"):
            self._update_mission_file({"neon_match_id": rec["neon_id"]})

    def _mission_sync_loop(self) -> None:
        while self.running:
            try:
                if ACTIVE_MISSION_FILE.exists():
                    m = json.loads(ACTIVE_MISSION_FILE.read_text(encoding="utf-8"))
                    sig = f"{m.get('id')}:{m.get('status')}:{m.get('description')}:{m.get('updated_at')}"
                    if sig != self._last_mission_sig:
                        self._last_mission_sig = sig
                        self.ui_events.put(("mission", m))
            except Exception:
                pass
            time.sleep(0.75)

    def _update_ui(self) -> None:
        if not self.running:
            return

        self.current_query = self.query_var.get().strip()
        self.current_coords = self._parse_coords()
        self.current_gemini_key = self.gemini_key_var.get().strip()
        self.current_openai_key = self.openai_key_var.get().strip()
        self.current_mode = self.mode_var.get()
        self.current_tg_token = self.tg_token_var.get().strip()
        self.current_tg_chat = self.tg_chat_var.get().strip()
        self.current_webhook = self.webhook_var.get().strip()

        # Drain UI events
        while True:
            try:
                kind, payload = self.ui_events.get_nowait()
            except queue.Empty:
                break

            if kind == "log":
                self.log_text.configure(state=tk.NORMAL)
                self.log_text.insert(tk.END, payload + "\n")
                self.log_text.see(tk.END)
                self.log_text.configure(state=tk.DISABLED)
            elif kind == "crop":
                thumb = payload.copy()
                thumb.thumbnail((340, 110))
                self._crop_photo = ImageTk.PhotoImage(thumb)
                self.crop_preview.configure(image=self._crop_photo, height=110)
            elif kind == "mission":
                mid = payload.get("id")
                status = str(payload.get("status") or "")
                desc = str(payload.get("description") or "").strip()
                if status == "searching" and desc:
                    self.active_mission_id = mid
                    self.query_var.set(desc)
                    self.current_query = desc
                    if payload.get("target_lat") is not None and payload.get("target_lon") is not None:
                        tlat, tlon = float(payload["target_lat"]), float(payload["target_lon"])
                        self.coords_var.set(f"{tlat:.6f}, {tlon:.6f}")
                        self.current_coords = (tlat, tlon)
                        self.mission_target = (tlat, tlon)
                    self.search_active = True
                    self.pause_btn.configure(text="Поиск: ВКЛ", bg="#15803d")
                    self.last_ai_dispatch = 0.0
                    self.alert_frame.configure(bg="#1e3a8a")
                    self.alert_label.configure(bg="#1e3a8a", fg="#ffffff")
                    self.alert_var.set(f"🚁 ЗАДАНИЕ #{mid}: ищем «{desc}»")
                    self._log(f"🚁 Получено задание с пульта спасателя #{mid}: «{desc}»")
                elif status in ("stopped", "completed", "cancelled"):
                    self.search_active = False
                    self.pause_btn.configure(text="Поиск: ПАУЗА", bg="#991b1b")
                    self.alert_frame.configure(bg="#1b1f27")
                    self.alert_label.configure(bg="#1b1f27", fg="#cbd5e1")
                    self.alert_var.set(f"⏹ Задание #{mid} остановлено спасателем.")
                    self._log(f"⏹ Задание #{mid} остановлено спасателем.")
            elif kind == "match":
                res, alert = payload
                coords = alert["coordinates"]
                self.last_match_maps_url = coords["maps_url"]
                self.alert_frame.configure(bg="#7f1d1d")
                self.alert_label.configure(
                    bg="#7f1d1d",
                    fg="#ffffff",
                )
                self.alert_var.set(
                    f"НАЙДЕН ({res.confidence}%, {res.provider})! "
                    f"Координаты: {coords['lat']}, {coords['lon']} | {res.reason}"
                )
                self.map_btn.configure(state=tk.NORMAL)
                self._log(
                    f"🚨 СОВПАДЕНИЕ ({res.confidence}%)! GPS: {coords['lat']}, {coords['lon']} "
                    f"-> {', '.join(alert['delivery'])}"
                )

        if self.serial_error:
            self.status_var.set(self.serial_error)

        with self.lock:
            img = self.latest_img.copy() if self.latest_img is not None else None
            boxes = list(self.latest_boxes)
            fps = self.fps
            kb = self.latest_kb
            rot = self.rotation

        preview_source = None
        if img is not None:
            if rot:
                img = img.rotate(-rot, expand=True)

            is_match_flash = time.monotonic() < self.match_highlight_until
            if boxes:
                draw = ImageDraw.Draw(img)
                color = "#ef4444" if is_match_flash else ("#facc15" if self.ai_busy else "#22c55e")
                tag = "MATCH!" if is_match_flash else ("AI CHECK..." if self.ai_busy else "PERSON")
                for x1, y1, x2, y2, conf in boxes:
                    draw.rectangle([x1, y1, x2, y2], outline=color, width=3)
                    draw.rectangle([x1, max(0, y1 - 18), min(img.width, x1 + 135), y1], fill=color)
                    draw.text((x1 + 4, max(0, y1 - 16)), f"{tag} {conf * 100:.0f}%", fill="#000000")

            preview_source = img.copy()

            w, h = img.size
            avail_w = max(200, self.video_label.winfo_width())
            avail_h = max(150, self.video_label.winfo_height())
            if avail_w > 220 and avail_h > 170:
                scale = min(avail_w / w, avail_h / h)
                nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
                if (nw, nh) != (w, h):
                    img = img.resize((nw, nh), Image.Resampling.BILINEAR)

            self._photo = ImageTk.PhotoImage(img)
            self.video_label.configure(image=self._photo)
            people_txt = f"Людей: {len(boxes)}"
            ai_txt = "ИИ проверяет..." if self.ai_busy else "Готов"
            self.status_var.set(f"{self.port} | {w}x{h} | {fps:.1f} FPS | {people_txt} | {ai_txt}")

        now_mono = time.monotonic()
        if now_mono - self._last_telemetry_ts >= 1.0:
            self._last_telemetry_ts = now_mono
            try:
                preview_b64 = None
                if preview_source is not None:
                    thumb = preview_source.convert("RGB")
                    thumb.thumbnail((320, 240))
                    buf = io.BytesIO()
                    thumb.save(buf, format="JPEG", quality=75)
                    preview_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                telem = {
                    "updated_epoch": time.time(),
                    "updated_at": iso_utc(),
                    "port": self.port,
                    "fps": round(fps, 1),
                    "people_count": len(boxes),
                    "ai_busy": self.ai_busy,
                    "search_active": self.search_active,
                    "active_query": self.current_query,
                    "mission_id": self.active_mission_id,
                    "serial_error": self.serial_error,
                    "preview_b64": preview_b64,
                }
                tmp = TELEMETRY_FILE.with_name(f"drone_telemetry.{os.getpid()}.{threading.get_ident()}.tmp")
                tmp.write_text(json.dumps(telem, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, TELEMETRY_FILE)
            except Exception:
                pass

        self.root.after(25, self._update_ui)

    def close(self) -> None:
        self.running = False
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    parser = argparse.ArgumentParser(description="ESP32-CAM YOLO + Vision AI Person Finder")
    parser.add_argument("--port", default=None, help="Serial port (e.g. COM9)")
    parser.add_argument("--baud", type=int, default=921600)
    parser.add_argument("--query", default="человек в красной куртке", help="Initial missing person description")
    parser.add_argument("--source", default="serial",
                        help="serial (ESP32-CAM, по умолчанию) | file:видео.mp4 | rtsp://... | screen[:N] (зеркало экрана DJI Fly)")
    parser.add_argument("--region", default=None, help="Область экрана left,top,width,height (для --source screen)")
    parser.add_argument("--imgsz", type=int, default=None, help="Вход YOLO (по умолчанию 320 для ESP32, 960 для видео DJI)")
    parser.add_argument("--conf", type=float, default=0.45, help="Порог уверенности YOLO")
    parser.add_argument("--fps", type=float, default=10.0, help="Целевая частота кадров для screen/stream")
    parser.add_argument("--loop", action="store_true", help="Зациклить видеофайл")
    parser.add_argument("--ai-cooldown", type=float, default=DEFAULT_AI_COOLDOWN_S,
                        help="Пауза между отправками кандидатов в ИИ, с (по умолчанию 1.5)")
    args = parser.parse_args()

    from video_source import parse_region

    port = args.port or (find_ch340_port() if args.source == "serial" else args.source)
    app = PersonFinderApp(
        port=port,
        baud=args.baud,
        initial_query=args.query,
        source=args.source,
        region=parse_region(args.region),
        imgsz=args.imgsz,
        conf=args.conf,
        target_fps=args.fps,
        loop=args.loop,
        ai_cooldown=args.ai_cooldown,
    )
    app.run()


if __name__ == "__main__":
    main()
