# SafeTrip Mangystau — Submission Manifest

- **Задача**: SafeTrip Mangystau — офлайн-помощник туриста и проверка рисков маршрута (AI Hackathon 2026, Актау)
- **Репозиторий**: https://github.com/otarernazar-eng/raycast
- **Статус**: ОФИЦИАЛЬНАЯ СДАЧА (корневой слой репозитория оставлен как вспомогательный эталон, см. корневой `SUBMISSION.md`)
- **Финальный коммит**: ЗАПОЛНИТЬ ПРИ СДАЧЕ (`git rev-parse HEAD` после push; в тот же коммит его вписать нельзя)
- **Дата сборки пакета**: `2026-11-30`

## Чек-лист «перед сдачей»
- [ ] `git status` чистый, push выполнен, хэш коммита вписан выше.
- [ ] Пакет пересобран на машине-источнике (`python tools/pack_offline.py`) ПОСЛЕ финального коммита; размер и SHA-256 ниже обновлены.
- [ ] Решено про веса Gemma: класть в пакет (`data/models/gemma-3-270m-q4/`) или нет; размер и ссылка записаны.
- [ ] На машине с Docker: `docker build -t safetrip .` и обе команды из п. 2 с `--network none`, затем `cmp` с `assess_val.jsonl` / `answers_val.jsonl`. (Docker в среде подготовки не запускался.)

## Офлайн-пакет (`out/safetrip_offline_bundle.zip`)
- **Проверяемость**: `out/*.zip` исключён из Git (`.gitignore`), поэтому приведённые ниже размер и SHA-256 относятся к архиву, собранному на машине-источнике ВМЕСТЕ с весами Gemma; из клона репозитория их проверить нельзя. Пересборка из клона без весов даёт другой архив (проверено: `22 168 051` байт; zip не детерминирован, его хэш при каждой сборке иной). После финальной сборки обязательно пересчитайте значения.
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

Сборка образа без интернета проходит: веса не скачиваются (`ARG WITH_SLM=0`). Онлайн-сборка с весами: `--build-arg WITH_SLM=1`; офлайн: положить файлы в `data/models/gemma-3-270m-q4/` (см. `README.md`).

### 3. Тесты и метрики валидации
```bash
python -m unittest discover -s tests -v   # 27 тестов; тест SLM без весов пропускается: OK (skipped=1)
python tools/evaluate.py
```
Метрики посчитаны на val, который сгенерировала команда; это не скрытый тест жюри.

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
