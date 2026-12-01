# SafeTrip Mangystau — Submission Manifest

- **Задача**: SafeTrip Mangystau — офлайн-помощник туриста, пульт 112, поиск дроном и 3D/VR-макет (AI Hackathon 2026, Актау)
- **Репозиторий**: https://github.com/otarernazar-eng/raycast
- **Живое демо** (Render, бесплатный тариф; первая загрузка до минуты): https://safetrip-mangystau.onrender.com — код смены 112: `1120`; хостинг собирается из `render.yaml` + `safetrip_app/space/Dockerfile.render`, без модели Gemma (режим базы знаний), полёт дрона — симуляция
- **Статус**: ОФИЦИАЛЬНАЯ СДАЧА (корневой слой репозитория оставлен как вспомогательный эталон, см. корневой `SUBMISSION.md`)
- **Базовый коммит кода и CI-проверки**: `46936fa4d9dc01befa4ba1a4e72071a0f8c0c91e` (CI Docker `--network none`: https://github.com/otarernazar-eng/raycast/actions/runs/46670470606; CI E2E: https://github.com/otarernazar-eng/raycast/actions/runs/46670470641 — оба success)
- **Дата сборки пакета**: `2026-12-01`

## Чек-лист перед сдачей
- [x] `git status` чистый, push выполнен, хэш коммита и ссылка на репозиторий вписаны выше.
- [x] Офлайн-бандл собран (`out/safetrip_offline_bundle.zip`); размер и SHA-256 приведены ниже.
- [x] Веса `Gemma-3-270M-IT Q4 ONNX` (`327.59 МБ` в `data/models/gemma-3-270m-q4/`) скачиваются через `python tools/download_slm.py` (или `--build-arg WITH_SLM=1`); без весов (`WITH_SLM=0`) образ собирается и работает полностью офлайн.
- [x] Проверены `docker build --build-arg WITH_SLM=0 -t safetrip:latest .` и прогон `assess` / `ask` с `--network none` в GitHub Actions CI (https://github.com/otarernazar-eng/raycast/actions/runs/46670470606): `cmp -s` с `out/assess_val.jsonl` и `out/answers_val.jsonl` — `IDENTICAL`.

## Офлайн-пакет (`out/safetrip_offline_bundle.zip`)
- **Размер архива (с весами Gemma-3-270M Q4 ONNX)**: `346 914 729` байт (`~330.8 МиБ`), при лимите ТЗ `4 000 000 000` байт
- **SHA-256 (`out/safetrip_offline_bundle.zip`)**: `280c6fd74c5fcc91e334081c2deb9dec40395fc9e976d1320add105914f323ab`
- **Скачать офлайн-пакет**: https://github.com/otarernazar-eng/raycast/releases/download/v1.0-submission/safetrip_offline_bundle.zip (релиз: https://github.com/otarernazar-eng/raycast/releases/tag/v1.0-submission)
- **Проверка пакета**: собран из коммита `46936fa`, распакован в чистую папку и запущен по README: 144 теста OK, ответы `val` IDENTICAL, локальная Gemma отвечает офлайн (плашка «🧠 Gemma-3-270M · ~3 с · офлайн»).

## Команды воспроизведения (100% офлайн)

### 1. CLI по разделу 5 (с поддержкой `--graph`)
```bash
python -m safetrip assess --trips data/trips_val.jsonl --graph data/geo/test_graph.geojson --out assess_val.jsonl
python -m safetrip ask    --questions data/qa_val.jsonl --out answers_val.jsonl
```

### 2. Docker без сети (`--network none`)
```bash
docker build -t safetrip .
docker run --rm --network none -v "$(pwd)/out:/app/out" safetrip assess --trips data/trips_val.jsonl --graph data/geo/test_graph.geojson --out out/assess_val.jsonl
docker run --rm --network none -v "$(pwd)/out:/app/out" safetrip ask --questions data/qa_val.jsonl --out out/answers_val.jsonl
```
Проверено в GitHub Actions (`app-layer`, `--network none`): `out/assess_val.jsonl` (`83,321` байт) и `out/answers_val.jsonl` (`25,541` байт) совпадают побайтово (`IDENTICAL`).

### 3. Тесты и метрики валидации
```bash
python -m unittest discover -s tests -v   # 144 теста (43 в test_spec.py + 90 в test_platform.py + 11 в test_weather.py): OK (skipped=1 без весов Gemma)
python tools/evaluate.py
```
Метрики посчитаны на `val`, который сгенерировала команда для самопроверки; это не скрытый тест жюри.
- **Время ответа `ask` на ноутбуке (CPU)**:
  - Без SLM (`use_slm=False`, N=96): среднее **39.04 мс**, медиана **39.66 мс**, P95 **65.64 мс**
  - С `Gemma-3-270M Q4 ONNX` (`use_slm=True`, N=11): холодный старт **1979.6 мс**, ответ среднее **1195.9 мс**, медиана **1159.5 мс** (~25.4 токена)
- **Не измерено на физическом железе / в поле**:
  - FPS 3D/VR-макета на шлеме Meta Quest 3 (`T09`): **не измерено** (шлем не подключался).
  - Полевая точность и задержка обнаружения ESP32-CAM с дрона на высотах 5 / 10 / 15 м (`T10`): **не измерено** (параметры ячеек 40×40 м и 5 батарей на круг 150 м подписаны в интерфейсе и API как расчётная оценка, полем не подтверждены).
  - Захват камеры DJI через зеркалирование экрана `scrcpy` (`T11`): **не измерено**.

### 4. Демо-продукт (веб-интерфейс туриста, пульт 112 и 3D-макет `/3d/`)
```bash
python main.py
# http://127.0.0.1:8000       (приложение туриста и пульт 112)
# http://127.0.0.1:8000/3d/   (офлайн 3D/VR-макет Мангистау)
```

## Чеклист артефактов (раздел 10 ТЗ)
- [x] Код и модули (`safetrip/`, `main.py`, `web/index.html`, `static/3d/`, `static/shared/`)
- [x] `Makefile`, `Dockerfile`, `pyproject.toml`, `requirements.txt`, `requirements-neon.txt`
- [x] `README.md` и `SUBMISSION.md`
- [x] Сторонние компоненты, данные и ИИ-инструменты (п. 5.4.5): [`docs/THIRD_PARTY.md`](../docs/THIRD_PARTY.md)
- [x] `data/kb/places.jsonl` (106 объектов Мангистау с источниками и датами)
- [x] `data/geo/roads.geojson` и геослои (`sor`, `coverage`, `cliffs`, `restricted`) + `test_graph.geojson`
- [x] `data/mitigations.csv` (13 мер на 3 языках ко всем 12 факторам)
- [x] `data/trips_train.jsonl` (20) и `data/trips_val.jsonl` (52)
- [x] `data/qa_train.jsonl` (30) и `data/qa_val.jsonl` (96, по 32 на `ru / kk / en`)
- [x] `data/schemas/*.schema.json`
- [x] `assess_val.jsonl` и `answers_val.jsonl` (macro-F1 `1.0`, Hybrid QA `96/96` vs Baseline `83/96`, 0 выдуманных фактов)
