# SUBMISSION — SafeTrip Mangystau

> **ОФИЦИАЛЬНАЯ СДАЧА: слой `safetrip_app/`** (приложение, Gemma-SLM, SOS, пульт 112, дрон, 3D/VR-макет). Его манифест: [`safetrip_app/SUBMISSION.md`](safetrip_app/SUBMISSION.md), сборка и запуск: [`safetrip_app/README.md`](safetrip_app/README.md).
> Корневой слой (этот файл, `Dockerfile`, `safetrip/`, `data/`) оставлен рабочим как эталонный CLI/веб-демо на отдельной базе (117 объектов, 25 поездок, 90 вопросов). Данные двух слоёв не взаимозаменяемы (разные графы дорог: `AKTAU/ZHETIBAY` против `A/C`), поэтому каждый слой запускается со своими файлами.

## Чек-лист перед сдачей
- [x] `git status` чистый; всё закоммичено и отправлено (`git push`), секреты (`.env`, `.shift_secret`, `data/local`, `alerts.json`) исключены.
- [x] Хэш коммита и ссылка на репозиторий записаны ниже.
- [x] Проверены `docker build` и прогон `assess` / `ask` с `--network none` для обоих слоёв (`root-layer` и `app-layer`) в GitHub Actions CI (`docker-offline-check`, запуск https://github.com/otarernazar-eng/raycast/actions/runs/46494842418): побайтовое сравнение `cmp -s` с `assess_val.jsonl` и `answers_val.jsonl` — `IDENTICAL`.
- [x] Для слоя `safetrip_app`: веса `Gemma-3-270M-IT Q4 ONNX` (`327.59 МБ`, `model_q4.onnx_data` = `307.97 МБ`) скачиваются скриптом `python safetrip_app/tools/download_slm.py` (или при сборке `--build-arg WITH_SLM=1`); без весов приложение и образ (`WITH_SLM=0`) работают полностью офлайн от базы знаний.
- [x] Метрики на `val` подписаны честно: выборка `val` сгенерирована командой для самопроверки, это не скрытый тест жюри.

## Реквизиты
- **Проект**: SafeTrip Mangystau — единая офлайн-платформа безопасности туристов (сайт/телефон → пульт 112 → дрон; 3D/VR-макет)
- **Трек**: AI Hackathon 2026 (Актау, Mangystau Hub)
- **Репозиторий**: https://github.com/otarernazar-eng/raycast
- **Базовый коммит кода и CI-проверки**: `45a2be7` (CI Docker `--network none`: https://github.com/otarernazar-eng/raycast/actions/runs/46507779747; CI E2E `scripts/e2e_platform.py`: https://github.com/otarernazar-eng/raycast/actions/runs/46507779692)

## Офлайн-пакет корневого слоя (`dist/safetrip_offline_bundle.tar.gz`)
- **Размер архива в репозитории**: `35,758` байт (`SHA-256`: `ea45b426403f4e9e2dc176c55c4fb5459dafc851a1e93b8cb11a6480ac59e332`, распакованный размер `284,905` байт, лимит `4,000,000,000` байт).
- **Детерминированная пересборка (`python scripts/build_package.py --out <path>`)**:
  - Распакованный размер (`LF`): `281,212` байт (лимит `4,000,000,000` байт)
  - Размер архива: `35,008` байт
  - `SHA-256`: `9710e5f36af8a9bc12516505d7461168a8459b78f719b3d00b12c6eeb657d21e`

## Проверка корневого слоя в Docker без сети (`--network none`)
```bash
docker build -t safetrip-mangystau:latest .
docker run --rm --network none --cpus=4 --memory=8g -v "$PWD:/work" safetrip-mangystau:latest \
  safetrip assess --trips /work/data/trips_val.jsonl --graph /work/data/geo/roads.geojson --out /work/assess_check.jsonl
docker run --rm --network none --cpus=4 --memory=8g -v "$PWD:/work" safetrip-mangystau:latest \
  safetrip ask --questions /work/data/qa_val.jsonl --graph /work/data/geo/roads.geojson --out /work/answers_check.jsonl
```
Проверено в GitHub Actions (`root-layer`, `ubuntu-latest`, `--network none`) и локально (`fc /b`): `assess_check.jsonl` (`74,138` байт) и `answers_check.jsonl` (`30,911` байт) побайтово совпадают с `assess_val.jsonl` и `answers_val.jsonl` (`IDENTICAL`).

## Сводка проверок и измерений (честный статус)
- **Тесты**:
  - Корневой слой (`python -m pytest -q tests`): **11 passed**
  - Официальный слой (`cd safetrip_app && python -m unittest discover -s tests`): **109 passed, 0 skipped** (27 тестов `test_spec.py` + 82 теста `test_platform.py`)
  - Модуль дрона (`cd esp32_cam_usb && python -m pytest -q tests`): **45 passed**
  - Сквозной E2E-контракт (`python scripts/e2e_platform.py`, без сети): **7/7 шагов PASSED** (CI: `.github/workflows/e2e.yml`)
- **Время ответа `ask` (`safetrip_app`, CPU)**:
  - Без SLM (N=96, `qa_val.jsonl`): среднее **39.04 мс**, медиана **39.66 мс**, P95 **65.64 мс**
  - С локальной моделью `Gemma-3-270M Q4 ONNX` (N=11): холодная загрузка **1979.6 мс**, ответ среднее **1195.9 мс**, медиана **1159.5 мс** (~25.4 токена)
- **Физическое железо и полевые замеры**:
  - **FPS 3D/VR-макета на шлеме Meta Quest 3 (`T09`)**: **не измерено** (шлем не был подключён по USB/ADB).
  - **Точность и задержка ESP32-CAM в полевом полёте на 5 / 10 / 15 м (`T10`)**: **не измерено** (параметры профиля `esp32cam` в `cells.py` и `safety.js` подписаны как расчётные допущения, полем не подтверждены).
  - **Захват основной камеры DJI через зеркалирование экрана `scrcpy` (`T11`)**: **не измерено** (дрон и телефон с DJI Fly не подключались).

## Сданные артефакты корневого слоя
- Код, `Dockerfile`, `Makefile`, `README.md`, `SUBMISSION.md`, `requirements*.txt`
- `data/`: `kb/places.jsonl` (117 объектов), `geo/roads.geojson` + слои (`sor`, `coverage`, `cliffs`, `restricted`), `mitigations.csv`, `trips_train.jsonl`, `trips_val.jsonl`, `qa_train.jsonl`, `qa_val.jsonl`, `schemas/*.json`
- `assess_val.jsonl` и `answers_val.jsonl` — эталонные результаты на валидации
- Офлайн веб-приложение корневого слоя (`safetrip serve`)
