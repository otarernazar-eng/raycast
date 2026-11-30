# Задание: Claude Pro (ноутбук 2) — всё, что требует железа и Windows

Ветка: `ai/claude-pro`. Прочитай сначала COMMON.md. Твоя зона: ТОЛЬКО запуск, измерения и отчёты. Исходный код не правь (кроме мелкого, явно указанного ниже). Если нужна правка кода — запиши в REPORT, координатор решит.

Зачем ты: единственный, у кого рядом железо (дрон DJI Mini 2, ESP32-CAM, Quest 2, Docker, интернет). Нам нужны ЦИФРЫ и записи экрана, а не обещания.

## Задачи по порядку (останавливайся на первой невозможной, пиши причину)

### 1. Docker без сети (критично для сдачи)
```
cd <корень репозитория>
docker build -t safetrip-mangystau:latest .
docker run --rm --network none --cpus=4 --memory=8g -v "%cd%:/work" safetrip-mangystau:latest safetrip assess --trips /work/data/trips_val.jsonl --graph /work/data/geo/roads.geojson --out /work/assess_check.jsonl
docker run --rm --network none --cpus=4 --memory=8g -v "%cd%:/work" safetrip-mangystau:latest safetrip ask --questions /work/data/qa_val.jsonl --graph /work/data/geo/roads.geojson --out /work/answers_check.jsonl
```
Готово: оба файла созданы; `fc /b assess_check.jsonl assess_val.jsonl` и `fc /b answers_check.jsonl answers_val.jsonl` — совпадают (или опиши различия). Запиши экран всего прогона. То же для слоя `safetrip_app/` (его Dockerfile; веса необязательны: `--build-arg WITH_SLM=0`).

### 2. Веса локальной модели и тесты
`cd safetrip_app && python tools/download_slm.py` (нужен интернет, ~308 МБ). Затем `python -m unittest discover -s tests -v`. Готово: 27 из 27 без пропусков. Замерь время ответа `ask` с моделью и без.

### 3. Данные региона и 3D на Quest 2
Скачать данные: `python tools/fetch_region.py --only bozzhyra tuzbair sherkala` (см. safetrip_app/static/3d/README.md). Запустить `cd safetrip_app && python main.py`. Quest: `adb reverse tcp:8000 tcp:8000`, в браузере Quest открыть `http://localhost:8000/3d/?fps`. Замерить fps в VR (72 — цель; медиана ≥ 68 — зачёт). Если ниже — `?q=light`. Проверить ссылки: `/3d/?mode=lost&lat=43.425&lon=54.06&h=3`. Готово: таблица fps (ПК и Quest, full/light), скриншоты.

### 4. Полевое испытание ESP32-CAM (когда будет погода и время)
Протокол: /home/claude/analysis/04_submission_evidence.md (раздел B; если файла нет — спроси координатора). Минимум: 3 высоты (5/10/15 м), по 10 проходов, фон и без человека. Метрики: найдено/всего, ложные срабатывания в минуту, задержка до записи в alerts.json. Это единственный способ получить честную цифру точности.

### 5. Камера DJI вместо ESP32 (ПОСЛЕДНИЙ приоритет, только если всё выше сделано)
Новый необязательный режим: `esp32_cam_usb/video_source.py`. Идея: телефон с DJI Fly подключён к пульту RC-N1, экран зеркалится на ноутбук (`scrcpy`, по Wi-Fi), берём область экрана.
```
pip install mss ultralytics
python video_source.py screen --pick-region      # обвести ТОЛЬКО видео, получить --region x,y,w,h
python video_source.py screen --region x,y,w,h --probe
python person_finder.py --source screen --region x,y,w,h --query "человек в чёрной футболке"
```
Готово: сколько кадров/с реально, задержка (оценка по секундомеру), виден ли человек с 20/30/40 м при imgsz=960, мешает ли интерфейс DJI Fly. Если не получилось — записать, что именно.

## Что вернуть
REPORT_claude-pro.md с таблицами цифр + записи экрана + список найденных проблем вне твоей зоны.
