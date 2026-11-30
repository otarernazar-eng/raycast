# SUBMISSION — SafeTrip Mangystau

- **Проект**: SafeTrip Mangystau — Офлайн-штурман для туристов и проверка рисков маршрута
- **Трек**: AI Hackathon 2026 (Актау, Mangystau Hub)
- **Финальный коммит**: `<вставьте хэш коммита после git commit & push>`
- **Репозиторий**: `<вставьте ссылку на репозиторий>`
- **Офлайн-пакет**: `dist/safetrip_offline_bundle.tar.gz`
  - **Распакованный размер (`data/`)**: `284,905` байт (лимит: `4,000,000,000` байт)
  - **Размер архива**: `35,758` байт
  - **SHA-256**: `ea45b426403f4e9e2dc176c55c4fb5459dafc851a1e93b8cb11a6480ac59e332`

## Проверка в Docker без сети (`--network none`)

```bash
docker build -t safetrip-mangystau:latest .
docker run --rm --network none --cpus=4 --memory=8g -v "$PWD:/work" safetrip-mangystau:latest \
  safetrip assess --trips /work/data/trips_val.jsonl --graph /work/data/geo/roads.geojson --out /work/assess_val.jsonl
docker run --rm --network none --cpus=4 --memory=8g -v "$PWD:/work" safetrip-mangystau:latest \
  safetrip ask --questions /work/data/qa_val.jsonl --graph /work/data/geo/roads.geojson --out /work/answers_val.jsonl
```

## Сданные артефакты
- Код, `Dockerfile`, `Makefile`, `README.md`, `SUBMISSION.md`
- `data/`: `kb/places.jsonl` (117 объектов), `geo/roads.geojson` + слои (`sor`, `coverage`, `cliffs`, `restricted`), `mitigations.csv`, `trips_train.jsonl`, `trips_val.jsonl`, `qa_train.jsonl`, `qa_val.jsonl`, `schemas/*.json`
- `assess_val.jsonl` и `answers_val.jsonl` — результаты на валидации
- Офлайн веб-приложение (`safetrip serve`, работает в режиме полёта)
