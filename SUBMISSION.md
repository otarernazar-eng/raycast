# SUBMISSION — SafeTrip Mangystau

> **ОФИЦИАЛЬНАЯ СДАЧА: слой `safetrip_app/`** (приложение, Gemma-SLM, SOS, пульт 112, дрон). Его манифест: [`safetrip_app/SUBMISSION.md`](safetrip_app/SUBMISSION.md), сборка и запуск: [`safetrip_app/README.md`](safetrip_app/README.md).
> Корневой слой (этот файл, `Dockerfile`, `safetrip/`, `data/`) оставлен рабочим как эталонный CLI/веб-демо на отдельной базе (117 объектов, 25 поездок, 90 вопросов). Данные двух слоёв НЕ взаимозаменяемы (разные графы дорог: `AKTAU/ZHETIBAY` против `A/C`), поэтому каждый слой запускать только со своими файлами.

## Чек-лист «перед сдачей» (заполнить, не пропускать)
- [ ] `git status` чистый; всё закоммичено и отправлено (`git push`).
- [ ] Хэш коммита записан ниже (хэш нельзя вписать в тот же коммит: укажите хэш предыдущего коммита или тег и скажите об этом).
- [ ] Ссылка на репозиторий записана ниже, репозиторий доступен жюри.
- [ ] На машине с Docker: `docker build` и обе команды ниже с `--network none`; `cmp` с `assess_val.jsonl` / `answers_val.jsonl` без отличий. (Docker-демон в среде подготовки не запускался: образ НЕ собирался, проверена только имитация через venv.)
- [ ] Для слоя `safetrip_app`: решено, кладутся ли веса Gemma (`WITH_SLM=1` или копирование файлов), и записаны их размер и ссылка (см. `safetrip_app/SUBMISSION.md`).
- [ ] Метрики на val называются честно: val сгенерирован командой, это не скрытый тест жюри.

## Реквизиты
- **Проект**: SafeTrip Mangystau — офлайн-штурман для туристов и проверка рисков маршрута
- **Трек**: AI Hackathon 2026 (Актау, Mangystau Hub)
- **Финальный коммит**: ЗАПОЛНИТЬ ПРИ СДАЧЕ (`git rev-parse HEAD` после push)
- **Репозиторий**: ЗАПОЛНИТЬ ПРИ СДАЧЕ (в `safetrip_app/SUBMISSION.md` указан https://github.com/otarernazar-eng/raycast)

## Офлайн-пакет корневого слоя (`dist/safetrip_offline_bundle.tar.gz`)
- **Размер архива**: `35,758` байт
- **SHA-256**: `ea45b426403f4e9e2dc176c55c4fb5459dafc851a1e93b8cb11a6480ac59e332` (пересчитано `sha256sum` по файлу в репозитории)
- **Распакованный размер**: `284,905` байт (лимит `4,000,000,000`)
- **Важно**: хэш и размеры относятся именно к приложенному архиву. Он собран на Windows: 17 файлов внутри с CRLF, поэтому распакованный размер больше, чем у `data/` в репозитории (`281,212` байт, LF); после замены CRLF на LF содержимое идентично. Прежняя версия `scripts/build_package.py` не была детерминированной (метки времени tar/gzip), поэтому пересборка ею даст другой хэш.
- **Детерминированная сборка**: `python scripts/build_package.py --out /tmp/bundle.tar.gz` (LF, порядок имён, mtime/uid/gid фиксированы). Из `data/` репозитория даёт `35,008` байт и SHA-256 `9710e5f36af8a9bc12516505d7461168a8459b78f719b3d00b12c6eeb657d21e` (проверено: два запуска из разных каталогов совпали; хэш может зависеть от версии zlib). Без `--out` скрипт перезапишет `dist/`, тогда обновите хэш выше.

## Проверка корневого слоя в Docker без сети (`--network none`)
```bash
docker build -t safetrip-mangystau:latest .
docker run --rm --network none --cpus=4 --memory=8g -v "$PWD:/work" safetrip-mangystau:latest \
  safetrip assess --trips /work/data/trips_val.jsonl --graph /work/data/geo/roads.geojson --out /work/assess_val.jsonl
docker run --rm --network none --cpus=4 --memory=8g -v "$PWD:/work" safetrip-mangystau:latest \
  safetrip ask --questions /work/data/qa_val.jsonl --graph /work/data/geo/roads.geojson --out /work/answers_val.jsonl
```
В образе заданы `WORKDIR /app`, `SAFETRIP_DATA_DIR=/app/data`, `SAFETRIP_STATIC_DIR=/app/static`: база знаний и меры берутся из `/app/data`, а не из `site-packages`. Если данные не найдены, CLI пишет понятную ошибку в stderr и завершается с кодом 2.
Имитация без Docker (выполнена): чистый venv, `pip install --no-deps --no-build-isolation .`, запуск из другого каталога с абсолютными путями и `SAFETRIP_DATA_DIR`; оба результата побайтово совпали с `assess_val.jsonl` и `answers_val.jsonl`.

## Сданные артефакты корневого слоя
- Код, `Dockerfile`, `Makefile`, `README.md`, `SUBMISSION.md`, `requirements*.txt`
- `data/`: `kb/places.jsonl` (117 объектов), `geo/roads.geojson` + слои (`sor`, `coverage`, `cliffs`, `restricted`), `mitigations.csv`, `trips_train.jsonl`, `trips_val.jsonl`, `qa_train.jsonl`, `qa_val.jsonl`, `schemas/*.json`
- `assess_val.jsonl` и `answers_val.jsonl` — результаты на валидации
- Офлайн веб-приложение корневого слоя (`safetrip serve`)
