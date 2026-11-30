"""Download quantized mobile-ready Gemma-3-270M-IT (Q4 ONNX) into data/models/gemma-3-270m-q4/."""

from __future__ import annotations

import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Tuple

import requests

ROOT = Path(__file__).resolve().parent.parent
MODEL_DIR = ROOT / "data" / "models" / "gemma-3-270m-q4"
BASE_URL = "https://huggingface.co/onnx-community/gemma-3-270m-it-ONNX/resolve/main"
CHUNK_BYTES = 4 * 1024 * 1024  # 4 MB

FILES: List[Tuple[str, str]] = [
    ("config.json", "config.json"),
    ("generation_config.json", "generation_config.json"),
    ("tokenizer_config.json", "tokenizer_config.json"),
    ("tokenizer.json", "tokenizer.json"),
    ("onnx/model_q4.onnx", "model_q4.onnx"),
    ("onnx/model_q4.onnx_data", "model_q4.onnx_data"),
]


def _get_head(url: str) -> Tuple[str, int]:
    r = requests.head(url, allow_redirects=True, timeout=20, headers={"User-Agent": "SafeTripMangystau/1.0"})
    r.raise_for_status()
    size = int(r.headers.get("Content-Length") or 0)
    return r.url, size


def _download_small(url: str, dest: Path, expected_size: int) -> None:
    if dest.exists() and expected_size > 0 and dest.stat().st_size == expected_size:
        print(f"[skip] {dest.name} ({expected_size} bytes)")
        return
    r = requests.get(url, timeout=60, headers={"User-Agent": "SafeTripMangystau/1.0"})
    r.raise_for_status()
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(r.content)
    if expected_size > 0 and part.stat().st_size != expected_size:
        raise RuntimeError(f"Size mismatch for {dest.name}: got {part.stat().st_size}, expected {expected_size}")
    os.replace(part, dest)
    print(f"[ok]   {dest.name} ({dest.stat().st_size / 1048576:.2f} MB)")


def _download_parallel_ranges(final_url: str, dest: Path, total_size: int) -> None:
    if dest.exists() and dest.stat().st_size == total_size:
        print(f"[skip] {dest.name} ({total_size / 1048576:.2f} MB)")
        return

    part = dest.with_suffix(dest.suffix + ".part")
    with open(part, "wb") as fh:
        fh.truncate(total_size)

    ranges = [(s, min(s + CHUNK_BYTES - 1, total_size - 1)) for s in range(0, total_size, CHUNK_BYTES)]
    lock = threading.Lock()
    done_bytes = [0]
    t0 = time.monotonic()

    def fetch_chunk(span: Tuple[int, int]) -> int:
        start, end = span
        expected = end - start + 1
        last_err: Exception | None = None
        for attempt in range(1, 4):
            try:
                resp = requests.get(
                    final_url,
                    headers={"Range": f"bytes={start}-{end}", "User-Agent": "SafeTripMangystau/1.0"},
                    timeout=60,
                )
                if resp.status_code not in (200, 206):
                    raise RuntimeError(f"HTTP {resp.status_code} for range {start}-{end}")
                data = resp.content
                if len(data) != expected:
                    raise RuntimeError(f"Short read {len(data)} != {expected} for {start}-{end}")
                with lock:
                    with open(part, "r+b") as fh:
                        fh.seek(start)
                        fh.write(data)
                    done_bytes[0] += len(data)
                return len(data)
            except Exception as exc:
                last_err = exc
                time.sleep(attempt * 1.0)
        raise RuntimeError(f"Failed range {start}-{end} after 3 attempts: {last_err}")

    print(f"[get]  {dest.name} ({total_size / 1048576:.2f} MB in {len(ranges)} chunks)...")
    with ThreadPoolExecutor(max_workers=12) as pool:
        total_got = sum(pool.map(fetch_chunk, ranges))

    if total_got != total_size or part.stat().st_size != total_size:
        raise RuntimeError(f"Final size mismatch for {dest.name}: {part.stat().st_size} != {total_size}")

    os.replace(part, dest)
    dt = max(0.01, time.monotonic() - t0)
    print(f"[ok]   {dest.name} ({total_size / 1048576:.2f} MB in {dt:.1f}s -> {(total_size / 1048576) / dt:.2f} MB/s)")


def main() -> int:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for remote_rel, local_name in FILES:
        url = f"{BASE_URL}/{remote_rel}"
        final_url, size = _get_head(url)
        dest = MODEL_DIR / local_name
        if size > 5 * 1024 * 1024:
            _download_parallel_ranges(final_url, dest, size)
        else:
            _download_small(final_url, dest, size)
    total_mb = sum(p.stat().st_size for p in MODEL_DIR.iterdir() if p.is_file()) / 1048576
    print(f"Model ready in {MODEL_DIR} ({total_mb:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
