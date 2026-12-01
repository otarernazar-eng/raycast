# SafeTrip Mangystau — RayCast

Комплексная офлайн-платформа для безопасности туристов в Мангистауской области и координации спасательных операций 112 / ДЧС (AI Hackathon 2026 — Актау).

## Какой слой что содержит (читать первым)

| Слой | Что внутри | Статус | Сборка и запуск |
|---|---|---|---|
| **`safetrip_app/`** | Приложение (туристы + пульт 112 + SOS + дрон), CLI `python -m safetrip`, гибридный RAG и Gemma-3-270M (веса опциональны), 106 объектов, 52 поездки, 96 вопросов | **Официальная сдача** | `cd safetrip_app`, см. [`safetrip_app/README.md`](safetrip_app/README.md) и [`safetrip_app/SUBMISSION.md`](safetrip_app/SUBMISSION.md) |
| **корень** (`safetrip/`, `data/`, `Dockerfile`, `tests/`) | Эталонный CLI `safetrip assess/ask/serve` и веб-демо на своей базе (117 объектов, 25 поездок, 90 вопросов), 11 тестов | Рабочий, вспомогательный | `pip install -r requirements-dev.txt && python -m pytest -q`; `docker build -t safetrip-mangystau .`; команды в [`SUBMISSION.md`](SUBMISSION.md) |
| `esp32_cam_usb/`, `models/` | Модуль камеры дрона (YOLO11n) и 3D-крепления | Дополнительно | см. раздел ниже |

Данные слоёв несовместимы (разные графы дорог): запускайте каждый слой только со своими `data/`.

### Где искать `data/` (корневой слой)
Порядок поиска: переменная `SAFETRIP_DATA_DIR`, затем `./data` относительно текущего каталога, затем рядом с пакетом. Если `kb/places.jsonl` нигде не найден, в stderr выводится предупреждение, а CLI завершается с кодом 2 (раньше молча работал с пустой базой). В Docker-образе: `WORKDIR /app`, `SAFETRIP_DATA_DIR=/app/data`.

Необязательные зависимости: `psycopg2-binary` для синхронизации с Neon (`pip install -r requirements-neon.txt` или `pip install ".[neon]"`); офлайн-сборке он не нужен.

## Структура репозитория

- **`safetrip_app/`** — Основное мобильно-адаптивное приложение SafeTrip Mangystau (FastAPI + офлайн-спутник Leaflet):
  - **Два входа**: режим **Туриста** (`Маршрут`, `Места`, `SOS` с геолокацией, `Помощник`) и пульт **Спасателя 112** (входящие СОС-предупреждения на карте + отправка поисковых заданий на дрон).
  - **Оценка рисков маршрута (`safetrip/assess.py`)**: 12 факторов риска, 106 объектов Мангистау, 45 дорожных участков (реальная геометрия OSRM/степи + анимированные 4WD маркеры), обходной безопасный маршрут (`Graph.safer_path`) и астрономический закат/восход NOAA (`safetrip/sun.py`).
  - **Локальная малая LLM на устройстве (`safetrip/slm.py`) + Hybrid RAG (`safetrip/hybrid.py`, `safetrip/qa.py`)**: квантованная 4-битная `Gemma-3-270M-IT` (ONNX Runtime CPU / Mobile NPU, `~327.6 МБ`), работающая полностью без интернета с контролем чисел и честным отказом (`96/96` на валидации `RU/KK/EN`, `0` выдуманных фактов).
- **`esp32_cam_usb/`** — Модуль бортовой камеры дрона (ESP32-CAM по USB-UART / CH340 + `YOLO11n` + Vision AI Gemini / OpenAI / Offline HSV):
  - `person_finder.py` — потоковый детектор людей и проверка описания (например, `человек в черной футболке`), автоматически принимает задания с пульта спасателя через `active_mission.json` и сохраняет совпадения с фото и GPS в Neon Postgres (`person_matches`).
  - `dashboard.py` — веб-дэшборд инцидентов камеры.
  - `esp32_cam_usb.ino` — прошивка ESP32-CAM.
- **`models/`** и **`scripts/generate_mini2_clip.py`** — 3D-печатные крепления DJI Mini 2 + ESP32-CAM (`.scad`, `.stl`, `.3mf`, `.obj`).

## Быстрый запуск SafeTrip Mangystau

1. Скопируйте `.env.example` в `.env.local` (опционально, для синхронизации SOS и совпадений дрона через Neon Postgres и Telegram).
2. Установите зависимости. Веса локальной модели (`308 МБ`, исключены из Git по ограничению GitHub 100 МБ) ОПЦИОНАЛЬНЫ: без них приложение работает в режиме «база знаний». Чтобы скачать их (нужен интернет; для офлайна см. `safetrip_app/README.md`):

```bash
cd safetrip_app
pip install -r requirements.txt
python tools/download_slm.py
```

3. Запустите веб-приложение (офлайн, http://127.0.0.1:8000):

```bash
python main.py
```

### Тесты, метрики и CLI (100% офлайн)

```bash
cd safetrip_app
python -m unittest discover -s tests -v
python tools/evaluate.py
python -m safetrip assess --trips data/trips_val.jsonl --graph data/geo/test_graph.geojson --out assess_val.jsonl
python -m safetrip ask --questions data/qa_val.jsonl --out answers_val.jsonl
```

### Запуск модуля камеры дрона (`esp32_cam_usb`)

```bash
cd esp32_cam_usb
python person_finder.py --port COM9 --query "человек в черной футболке"
```
