# SafeTrip Mangystau — Submission Manifest

- **Задача**: SafeTrip Mangystau — офлайн-помощник туриста и проверка рисков маршрута (AI Hackathon 2026, Актау)
- **Репозиторий**: https://github.com/otarernazar-eng/raycast
- **Дата сборки пакета**: `2026-11-30`

## Офлайн-пакет (`out/safetrip_offline_bundle.zip`)
- **Размер архива**: `344 418 371` байт (`~328.5 МБ`, распакованный пакет `data/` + `static/` включая `Gemma-3-270M Q4 ONNX`: `359 764 218` байт, лимит ТЗ `4 000 000 000` байт)
- **SHA-256**: `7b7de79fb151098722c5464d92c0f2ba29c5c752228687c15056ff941949cefd`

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

### 3. Тесты и метрики валидации
```bash
python -m unittest discover -s tests -v
python tools/evaluate.py
```

### 4. Демо-продукт (мобильный веб-интерфейс со спутниковой картой)
```bash
python main.py
# http://127.0.0.1:8000
```

## Чеклист артефактов (раздел 10 ТЗ)
- [x] Код и модули (`safetrip/`, `main.py`, `web/index.html`)
- [x] `Makefile`, `Dockerfile`, `pyproject.toml`, `requirements.txt`
- [x] `README.md` и `SUBMISSION.md`
- [x] `data/kb/places.jsonl` (106 объектов Мангистау с источниками и датами)
- [x] `data/geo/roads.geojson` и геослои (`sor`, `coverage`, `cliffs`, `restricted`) + `test_graph.geojson`
- [x] `data/mitigations.csv` (13 мер на 3 языках ко всем 12 факторам)
- [x] `data/trips_train.jsonl` (20) и `data/trips_val.jsonl` (52)
- [x] `data/qa_train.jsonl` (30) и `data/qa_val.jsonl` (96, по 32 на `ru / kk / en`)
- [x] `data/schemas/*.schema.json`
- [x] `assess_val.jsonl` и `answers_val.jsonl` (macro-F1 `1.0`, Hybrid QA `96/96` vs Baseline `83/96`, 0 выдуманных фактов)
