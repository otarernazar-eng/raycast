from __future__ import annotations

import base64
import io
import json
import os
import re
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np
import requests
from PIL import Image


@dataclass
class MatchResult:
    matched: bool
    confidence: int  # 0..100
    reason: str
    provider: str


# Russian & English color keyword -> list of HSV ranges ((h_low, s_low, v_low), (h_high, s_high, v_high))
COLOR_HSV_RANGES = {
    "red": {
        "keywords": ["красн", "алый", "бордов", "red", "crimson", "maroon"],
        "ranges": [((0, 90, 60), (10, 255, 255)), ((165, 90, 60), (180, 255, 255))],
        "label_ru": "красный",
    },
    "blue": {
        "keywords": ["син", "голуб", "джинс", "blue", "navy", "cyan"],
        "ranges": [((95, 70, 50), (135, 255, 255))],
        "label_ru": "синий/голубой",
    },
    "green": {
        "keywords": ["зелен", "зелён", "хаки", "салатов", "green", "olive"],
        "ranges": [((35, 60, 50), (88, 255, 255))],
        "label_ru": "зелёный",
    },
    "yellow": {
        "keywords": ["желт", "жёлт", "лимон", "yellow", "gold"],
        "ranges": [((18, 90, 80), (35, 255, 255))],
        "label_ru": "жёлтый",
    },
    "orange": {
        "keywords": ["оранжев", "рыж", "orange"],
        "ranges": [((10, 100, 80), (22, 255, 255))],
        "label_ru": "оранжевый",
    },
    "purple": {
        "keywords": ["фиолетов", "сиренев", "пурпур", "purple", "violet"],
        "ranges": [((130, 60, 50), (162, 255, 255))],
        "label_ru": "фиолетовый",
    },
    "pink": {
        "keywords": ["розов", "малин", "pink", "magenta"],
        "ranges": [((145, 50, 90), (175, 255, 255))],
        "label_ru": "розовый",
    },
    "white": {
        "keywords": ["бел", "светл", "white"],
        "ranges": [((0, 0, 185), (180, 45, 255))],
        "label_ru": "белый",
    },
    "black": {
        "keywords": ["черн", "чёрн", "темн", "тёмн", "black", "dark"],
        "ranges": [((0, 0, 0), (180, 255, 55))],
        "label_ru": "чёрный",
    },
    "gray": {
        "keywords": ["сер", "gray", "grey"],
        "ranges": [((0, 0, 60), (180, 45, 185))],
        "label_ru": "серый",
    },
}


def _pil_to_jpeg_b64(img: Image.Image, max_side: int = 640) -> str:
    copy = img.copy()
    copy.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    copy.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _extract_json_block(text: str) -> dict:
    text = text.strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        return json.loads(m.group(0))
    raise ValueError(f"Could not parse JSON from AI response: {text[:200]}")


GEMINI_FALLBACK_MODELS = (
    "gemini-flash-lite-latest",
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
    "gemini-3.8-flash",
)


def match_with_gemini(
    person_crop: Image.Image,
    full_frame: Image.Image,
    description: str,
    api_key: str,
    model: Optional[str] = None,
) -> MatchResult:
    prompt = (
        "Ты ИИ-система поиска пропавших людей с камеры.\n"
        f"Описание разыскиваемого человека: «{description}».\n"
        "На первом изображении — вырезанный человек, на втором — общий кадр.\n"
        "Определи, совпадает ли этот человек с описанием (цвет/тип одежды, аксессуары и т.д.).\n"
        "Верни СТРОГО JSON без markdown:\n"
        '{"match": true/false, "confidence": 0-100, "reason": "короткое объяснение на русском (1 предложение)"}'
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": "image/jpeg", "data": _pil_to_jpeg_b64(person_crop, 512)}},
                    {"inline_data": {"mime_type": "image/jpeg", "data": _pil_to_jpeg_b64(full_frame, 640)}},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }
    models_to_try = (model,) if model else GEMINI_FALLBACK_MODELS
    last_err = ""
    headers = {"x-goog-api-key": api_key}
    for m in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=20)
        except requests.RequestException as exc:
            last_err = f"{m}: {exc}"
            continue
        if resp.status_code in (404, 429, 500, 503):
            last_err = f"{m} HTTP {resp.status_code}: {resp.text[:160]}"
            continue
        if resp.status_code != 200:
            raise RuntimeError(f"Gemini HTTP {resp.status_code}: {resp.text[:250]}")
        data = resp.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        parsed = _extract_json_block(text)
        return MatchResult(
            matched=bool(parsed.get("match", False)),
            confidence=max(0, min(100, int(parsed.get("confidence", 0)))),
            reason=str(parsed.get("reason", "")),
            provider=f"Gemini ({m})",
        )
    raise RuntimeError(f"Все модели Gemini временно недоступны ({last_err})")


def match_with_openai(
    person_crop: Image.Image,
    full_frame: Image.Image,
    description: str,
    api_key: str,
    model: str = "gpt-4o-mini",
) -> MatchResult:
    from openai import OpenAI

    client = OpenAI(api_key=api_key)
    prompt = (
        "Ты ИИ-система поиска пропавших людей с камеры.\n"
        f"Описание разыскиваемого человека: «{description}».\n"
        "Определи, совпадает ли человек на фото с описанием.\n"
        'Верни СТРОГО JSON: {"match": true/false, "confidence": 0-100, "reason": "коротко на русском"}'
    )
    crop_b64 = _pil_to_jpeg_b64(person_crop, 512)
    full_b64 = _pil_to_jpeg_b64(full_frame, 640)
    resp = client.chat.completions.create(
        model=model,
        temperature=0.1,
        response_format={"type": "json_object"},
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{crop_b64}"}},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{full_b64}"}},
                ],
            }
        ],
    )
    parsed = _extract_json_block(resp.choices[0].message.content or "{}")
    return MatchResult(
        matched=bool(parsed.get("match", False)),
        confidence=max(0, min(100, int(parsed.get("confidence", 0)))),
        reason=str(parsed.get("reason", "")),
        provider=f"OpenAI ({model})",
    )


def match_offline_color(person_crop: Image.Image, description: str) -> MatchResult:
    """Fast offline HSV color matcher when no Vision API key is set."""
    low = description.lower()
    target_colors = [
        (cname, spec)
        for cname, spec in COLOR_HSV_RANGES.items()
        if any(kw in low for kw in spec["keywords"])
    ]

    rgb = np.array(person_crop.convert("RGB"))
    h, w = rgb.shape[:2]
    # Focus on torso/clothing region (center 60% width, 15%..80% height)
    y1, y2 = int(h * 0.15), max(int(h * 0.80), int(h * 0.15) + 1)
    x1, x2 = int(w * 0.20), max(int(w * 0.80), int(w * 0.20) + 1)
    roi = rgb[y1:y2, x1:x2]
    hsv = cv2.cvtColor(roi, cv2.COLOR_RGB2HSV)
    total_px = max(1, hsv.shape[0] * hsv.shape[1])

    if not target_colors:
        return MatchResult(
            matched=False,
            confidence=20,
            reason="Офлайн-режим: не указан цвет одежды в описании (для полного ИИ добавьте GEMINI_API_KEY).",
            provider="Offline-Color",
        )

    matched_labels = []
    ratios = []
    for _cname, spec in target_colors:
        mask = np.zeros(hsv.shape[:2], dtype=np.uint8)
        for lo, hi in spec["ranges"]:
            mask = cv2.bitwise_or(mask, cv2.inRange(hsv, np.array(lo, dtype=np.uint8), np.array(hi, dtype=np.uint8)))
        ratio = float(np.count_nonzero(mask)) / total_px
        ratios.append((spec["label_ru"], ratio))
        if ratio >= 0.12:
            matched_labels.append(f"{spec['label_ru']} ({ratio * 100:.0f}%)")

    best_ratio = max(r for _, r in ratios)
    is_match = len(matched_labels) > 0
    confidence = int(min(95, max(10, best_ratio * 220))) if is_match else int(min(45, best_ratio * 200))
    summary = ", ".join(f"{lbl}: {r * 100:.0f}%" for lbl, r in ratios)
    reason = (
        f"Офлайн-совпадение по цвету одежды: {', '.join(matched_labels)}"
        if is_match
        else f"Офлайн-проверка: нужный цвет не найден ({summary})"
    )
    return MatchResult(matched=is_match, confidence=confidence, reason=reason, provider="Offline-Color")


def evaluate_person(
    person_crop: Image.Image,
    full_frame: Image.Image,
    description: str,
    gemini_key: Optional[str] = None,
    openai_key: Optional[str] = None,
    mode: str = "auto",
) -> MatchResult:
    gemini_key = (gemini_key or os.getenv("GEMINI_API_KEY") or "").strip()
    openai_key = (openai_key or os.getenv("OPENAI_API_KEY") or "").strip()

    if mode == "gemini" or (mode == "auto" and gemini_key):
        if not gemini_key:
            raise RuntimeError("GEMINI_API_KEY не указан")
        return match_with_gemini(person_crop, full_frame, description, gemini_key)

    if mode == "openai" or (mode == "auto" and openai_key):
        if not openai_key:
            raise RuntimeError("OPENAI_API_KEY не указан")
        return match_with_openai(person_crop, full_frame, description, openai_key)

    return match_offline_color(person_crop, description)
