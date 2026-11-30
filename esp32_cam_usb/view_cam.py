import argparse
import io
import struct
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path

import serial
import serial.tools.list_ports
from PIL import Image, ImageTk

MAGIC = b"\xAA\x55\xDE\xAD"


def find_ch340_port() -> str:
    ports = list(serial.tools.list_ports.comports())
    for p in ports:
        desc = f"{p.description} {p.hwid}".upper()
        if "CH340" in desc or "1A86:7523" in desc:
            return p.device
    if ports:
        return ports[0].device
    raise RuntimeError("No COM ports found. Check USB connection.")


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


class Esp32CamViewer:
    def __init__(self, port: str, baud: int) -> None:
        self.port = port
        self.baud = baud
        self.rotation = 0
        self.running = True
        self.lock = threading.Lock()
        self.latest_img: Image.Image | None = None
        self.latest_kb = 0.0
        self.fps = 0.0
        self.error_msg: str | None = None

        self.root = tk.Tk()
        self.root.title(f"ESP32-CAM Live ({port})")
        self.root.configure(bg="#111111")
        self.root.geometry("720x560")
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(500, lambda: self.root.attributes("-topmost", False))

        top = tk.Frame(self.root, bg="#1b1b1b", pady=6, padx=10)
        top.pack(fill=tk.X)

        self.status_var = tk.StringVar(value=f"Connecting to {port} @ {baud}...")
        tk.Label(
            top,
            textvariable=self.status_var,
            fg="#4ade80",
            bg="#1b1b1b",
            font=("Segoe UI", 10, "bold"),
        ).pack(side=tk.LEFT)

        tk.Button(
            top, text="Snapshot (S)", command=self.save_snapshot, bg="#2d2d2d", fg="white", relief=tk.FLAT, padx=10
        ).pack(side=tk.RIGHT, padx=(6, 0))
        tk.Button(
            top, text="Rotate (R)", command=self.rotate, bg="#2d2d2d", fg="white", relief=tk.FLAT, padx=10
        ).pack(side=tk.RIGHT)

        self.canvas_label = tk.Label(self.root, bg="#111111")
        self.canvas_label.pack(expand=True, fill=tk.BOTH)
        self._photo: ImageTk.PhotoImage | None = None

        self.root.bind("q", lambda _e: self.close())
        self.root.bind("Q", lambda _e: self.close())
        self.root.bind("<Escape>", lambda _e: self.close())
        self.root.bind("r", lambda _e: self.rotate())
        self.root.bind("R", lambda _e: self.rotate())
        self.root.bind("s", lambda _e: self.save_snapshot())
        self.root.bind("S", lambda _e: self.save_snapshot())
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.reader_thread = threading.Thread(target=self._read_loop, daemon=True)
        self.reader_thread.start()

        self.root.after(20, self._update_ui)

    def rotate(self) -> None:
        self.rotation = (self.rotation + 90) % 360

    def save_snapshot(self) -> None:
        with self.lock:
            img = self.latest_img.copy() if self.latest_img is not None else None
        if img is None:
            return
        if self.rotation:
            img = img.rotate(-self.rotation, expand=True)
        out = Path(__file__).parent / f"snapshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
        img.save(out, quality=92)
        self.status_var.set(f"Saved: {out.name}")

    def _read_loop(self) -> None:
        try:
            ser = open_serial(self.port, self.baud)
        except Exception as exc:
            self.error_msg = f"Failed to open {self.port}: {exc}"
            return

        buf = bytearray()
        frame_count = 0
        fps_t0 = time.monotonic()

        try:
            while self.running:
                chunk = ser.read(ser.in_waiting or 4096)
                if chunk:
                    buf.extend(chunk)
                    if b"CAM_INIT_FAILED" in buf:
                        self.error_msg = "ESP32 reported CAM_INIT_FAILED"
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
            if self.running:
                self.error_msg = f"Serial error: {exc}"
        finally:
            try:
                ser.close()
            except Exception:
                pass

    def _update_ui(self) -> None:
        if not self.running:
            return
        if self.error_msg:
            self.status_var.set(f"ERROR: {self.error_msg}")

        with self.lock:
            img = self.latest_img
            kb = self.latest_kb
            fps = self.fps

        if img is not None:
            disp = img.rotate(-self.rotation, expand=True) if self.rotation else img
            w, h = disp.size
            avail_w = max(160, self.canvas_label.winfo_width())
            avail_h = max(120, self.canvas_label.winfo_height())
            if avail_w > 200 and avail_h > 150:
                scale = min(avail_w / w, avail_h / h)
                new_w, new_h = max(1, int(w * scale)), max(1, int(h * scale))
                if (new_w, new_h) != (w, h):
                    disp = disp.resize((new_w, new_h), Image.Resampling.BILINEAR)

            self._photo = ImageTk.PhotoImage(disp)
            self.canvas_label.configure(image=self._photo)
            self.status_var.set(f"{self.port} | {w}x{h} | {fps:.1f} FPS | {kb:.1f} KB")

        self.root.after(20, self._update_ui)

    def close(self) -> None:
        self.running = False
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    parser = argparse.ArgumentParser(description="Live viewer for ESP32-CAM over USB Serial")
    parser.add_argument("--port", default=None, help="Serial port (e.g. COM9). Auto-detects CH340 if omitted.")
    parser.add_argument("--baud", type=int, default=921600, help="Baud rate (default: 921600)")
    args = parser.parse_args()

    port = args.port or find_ch340_port()
    viewer = Esp32CamViewer(port, args.baud)
    viewer.run()


if __name__ == "__main__":
    main()
